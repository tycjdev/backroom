from datetime import UTC, date, datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo, available_timezones

from fastapi import APIRouter, Depends, Response
from pydantic import Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backroom import __version__
from backroom.api.common import Email, Schema
from backroom.api.schemas_core import UserOut
from backroom.auth import DB, CurrentUser, require
from backroom.db import get_db
from backroom.errors import Problem
from backroom.models import Setting, User
from backroom.security import hash_password, password_problem
from backroom.services import audit
from backroom.services.sessions import start_session

router = APIRouter(tags=["system"])

DEFAULT_SETTINGS: dict[str, Any] = {
    "org_name": "Backroom",
    "timezone": "Asia/Manila",
    "currency": "PHP",
    "alert_lead_days": [90, 30, 7],
}


def get_settings_map(db: Session) -> dict[str, Any]:
    stored = {s.key: s.value for s in db.scalars(select(Setting))}
    return {**DEFAULT_SETTINGS, **{k: v for k, v in stored.items() if k in DEFAULT_SETTINGS}}


def org_today(db: Session) -> date:
    """Today's date in the organisation's time zone."""
    return datetime.now(ZoneInfo(get_settings_map(db)["timezone"])).date()


@router.get("/health", include_in_schema=False)
def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/ready", include_in_schema=False)
def ready(db: Annotated[Session, Depends(get_db)]) -> dict:
    db.execute(text("select 1"))
    return {"status": "ready"}


class SetupStatus(Schema):
    needs_setup: bool
    version: str
    org_name: str
    demo_mode: bool


@router.get("/setup/status", response_model=SetupStatus)
def setup_status(db: DB) -> SetupStatus:
    from backroom.config import get_settings

    count = db.scalar(select(func.count()).select_from(User)) or 0
    return SetupStatus(
        needs_setup=count == 0,
        version=__version__,
        org_name=get_settings_map(db)["org_name"],
        demo_mode=get_settings().demo_mode,
    )


class SetupIn(Schema):
    org_name: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=120)
    email: Email
    password: str
    timezone: str = "Asia/Manila"
    currency: str = Field(default="PHP", min_length=3, max_length=3)
    starter: bool = Field(default=False, description="Also add a Service Desk group, categories and request forms.")

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if v not in available_timezones():
            raise ValueError("Unknown time zone")
        return v


@router.post("/setup", response_model=UserOut, status_code=201)
def setup(body: SetupIn, db: DB, response: Response) -> User:
    # Serialise concurrent setup attempts so only one admin can ever be created this way.
    db.execute(text("select pg_advisory_xact_lock(7001)"))
    if (db.scalar(select(func.count()).select_from(User)) or 0) > 0:
        raise Problem(409, "Backroom is already set up. Sign in instead.", code="already_setup")
    if msg := password_problem(body.password):
        raise Problem(422, msg, code="weak_password", errors=[{"field": "password", "message": msg}])
    user = User(
        email=body.email.lower(),
        name=body.name.strip(),
        password_hash=hash_password(body.password),
        roles=["admin", "agent"],
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    for key, value in (
        ("org_name", body.org_name.strip()),
        ("timezone", body.timezone),
        ("currency", body.currency.upper()),
    ):
        db.merge(Setting(key=key, value=value))
    db.flush()
    from backroom.services.desk import install_defaults

    install_defaults(db, body.timezone)
    if body.starter:
        from backroom.services.starter import install_starter

        install_starter(db, user)
    audit.record(db, user, "setup", "system", None, f"Set up Backroom for {body.org_name.strip()}")
    start_session(db, user, response, None)
    db.commit()
    return user


class SettingsOut(Schema):
    org_name: str
    timezone: str
    currency: str
    alert_lead_days: list[int]


class SettingsIn(Schema):
    org_name: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    alert_lead_days: list[int] | None = Field(default=None, min_length=1, max_length=5)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None and v not in available_timezones():
            raise ValueError("Unknown time zone")
        return v

    @field_validator("alert_lead_days")
    @classmethod
    def _days(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return v
        if any(d < 1 or d > 365 for d in v):
            raise ValueError("Each lead time must be 1 to 365 days")
        return sorted(set(v), reverse=True)


@router.get("/settings", response_model=SettingsOut)
def read_settings(db: DB, _: CurrentUser) -> dict:
    return get_settings_map(db)


@router.patch("/settings", response_model=SettingsOut)
def update_settings(body: SettingsIn, db: DB, p: Annotated[Any, Depends(require())]) -> dict:
    before = get_settings_map(db)
    changes = body.model_dump(exclude_none=True)
    if "currency" in changes:
        changes["currency"] = changes["currency"].upper()
    for key, value in changes.items():
        db.merge(Setting(key=key, value=value))
    db.flush()
    after = get_settings_map(db)
    b, a = audit.diff(before, after)
    if a:
        audit.record(db, p, "update", "settings", None, "Changed settings", b, a)
    db.commit()
    return after
