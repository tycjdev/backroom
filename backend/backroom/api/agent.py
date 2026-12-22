"""Inventory agent: enrolment tokens, enrolment, reports, software and licence compliance."""

import re
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backroom.api.common import Page, Schema, _decode, _encode, paginate
from backroom.api.schemas_cmdb import CIRef
from backroom.api.schemas_core import UserRef
from backroom.auth import DB, STAFF, Principal, require
from backroom.config import get_settings
from backroom.errors import Problem, not_found
from backroom.models import Agent, ConfigurationItem, EnrolmentToken, Licence, LicenceSeat, Product, SoftwareInstall
from backroom.security import hash_token
from backroom.services import audit, desk, inventory

router = APIRouter(tags=["agent and software"])
Staff = Annotated[Principal, Depends(require(*STAFF))]
Admin = Annotated[Principal, Depends(require())]
TOKEN_PREFIX = "bke_"
AGENT_KEY_PREFIX = "bka_"
REPORT_EVERY = timedelta(hours=24)
MIN_GAP = timedelta(seconds=60)


# ---- inventory payload ---------------------------------------------------------------------------


def _cut(n: int):
    def f(v):
        return v[:n] if isinstance(v, str) else v

    return f


class OsInfo(Schema):
    family: str = Field(max_length=20)
    name: str | None = Field(default=None, max_length=120)
    version: str | None = Field(default=None, max_length=60)
    build: str | None = Field(default=None, max_length=60)
    kernel: str | None = Field(default=None, max_length=120)

    @field_validator("family")
    @classmethod
    def _fam(cls, v: str) -> str:
        v = v.lower()
        if v not in ("windows", "darwin", "linux"):
            raise ValueError("family must be windows, darwin or linux")
        return v


class Disk(Schema):
    mount: str = Field(max_length=120)
    size_gb: float = Field(ge=0, le=10**6)
    free_gb: float = Field(ge=0, le=10**6)


class Hardware(Schema):
    manufacturer: str | None = None
    model: str | None = None
    serial: str | None = None
    chassis: str | None = None
    cpu: str | None = None
    cores: int | None = Field(default=None, ge=0, le=4096)
    memory_mb: int | None = Field(default=None, ge=0, le=64 * 1024 * 1024)
    disks: list[Disk] = Field(default=[], max_length=64)
    _c = field_validator("manufacturer", "model", "serial", "chassis", "cpu")(_cut(160))


class Nic(Schema):
    name: str = Field(max_length=80)
    mac: str | None = Field(default=None, max_length=40)
    ipv4: list[str] = Field(default=[], max_length=16)


class Software(Schema):
    name: str
    version: str | None = None
    publisher: str | None = None
    _c = field_validator("name", "version", "publisher")(_cut(255))


class Inventory(Schema):
    agent_version: str = Field(max_length=20)
    hostname: str = Field(min_length=1, max_length=120)
    os: OsInfo
    hardware: Hardware = Hardware()
    network: list[Nic] = Field(default=[], max_length=64)
    last_user: str | None = Field(default=None, max_length=120)
    uptime_seconds: int | None = Field(default=None, ge=0)
    software: list[Software] = Field(default=[], max_length=10000)


class EnrolIn(Schema):
    token: str = Field(min_length=10, max_length=200)
    inventory: Inventory


class EnrolOut(Schema):
    agent_id: int
    agent_key: str
    item_id: int
    report_every_seconds: int


class ReportOut(Schema):
    item_id: int
    report_every_seconds: int


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


# ---- the agent's own endpoints -------------------------------------------------------------------


@router.post("/agent/enrol", response_model=EnrolOut, status_code=201)
def enrol(body: EnrolIn, request: Request, db: DB) -> dict:
    """Swaps an enrolment token for a per-device key, and files the first inventory."""
    tok = (
        db.scalars(
            select(EnrolmentToken)
            .where(EnrolmentToken.token_hash == hash_token(body.token))
            .with_for_update(of=EnrolmentToken)
        )
        .unique()
        .first()
    )
    now = desk.now()
    if (
        tok is None
        or tok.revoked_at is not None
        or (tok.expires_at is not None and tok.expires_at <= now)
        or (tok.max_uses is not None and tok.uses >= tok.max_uses)
    ):
        raise Problem(401, "That enrolment token isn't valid. Ask your Backroom admin for a new one.", code="bad_token")
    inv = body.inventory.model_dump()
    serial = inventory.clean_serial(inv["hardware"].get("serial"))
    ci = inventory.find_item(db, inv["hostname"], serial)
    if ci is None:
        ci = inventory.new_item(db, inv)
        created = True
    else:
        created = False
        old = db.scalars(select(Agent).where(Agent.ci_id == ci.id)).first()
        if old is not None:
            db.delete(old)  # a reinstall replaces the old agent for this device
            db.flush()
    key = f"{AGENT_KEY_PREFIX}{secrets.token_urlsafe(32)}"
    agent = Agent(
        ci_id=ci.id,
        key_hash=hash_token(key),
        token_id=tok.id,
        hostname=inv["hostname"][:120],
        os_family=inv["os"]["family"],
        agent_version=inv["agent_version"],
    )
    db.add(agent)
    db.flush()
    inventory.apply(db, agent, ci, inv, _ip(request))
    tok.uses += 1
    tok.last_used_at = now
    audit.record(
        db,
        "agent",
        "enrol",
        "item",
        ci.id,
        f"Agent enrolled {ci.name}" + (" as a new device" if created else ", matched to an existing record"),
    )
    db.commit()
    return {
        "agent_id": agent.id,
        "agent_key": key,
        "item_id": ci.id,
        "report_every_seconds": int(REPORT_EVERY.total_seconds()),
    }


def _agent(request: Request, db: Session) -> Agent:
    auth = request.headers.get("authorization", "")
    key = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not key.startswith(AGENT_KEY_PREFIX):
        raise Problem(401, "Send the agent key as a bearer token.", code="bad_token")
    agent = (
        db.scalars(select(Agent).where(Agent.key_hash == hash_token(key)).with_for_update(of=Agent)).unique().first()
    )
    if agent is None or agent.revoked_at is not None:
        raise Problem(401, "This agent was removed. Enrol it again.", code="bad_token")
    return agent


@router.post("/agent/report", response_model=ReportOut)
def report(body: Inventory, request: Request, db: DB) -> dict:
    agent = _agent(request, db)
    if agent.last_report_at and desk.now() - agent.last_report_at < MIN_GAP:
        raise Problem(429, "Too soon. Reports are accepted once a minute at most.", code="too_soon")
    ci = db.get(ConfigurationItem, agent.ci_id)
    assert ci is not None
    inventory.apply(db, agent, ci, body.model_dump(), _ip(request))
    db.commit()
    return {"item_id": ci.id, "report_every_seconds": int(REPORT_EVERY.total_seconds())}


# ---- admin: tokens and agents --------------------------------------------------------------------


class TokenIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    expires_in_days: int | None = Field(default=30, ge=1, le=3650)
    max_uses: int | None = Field(default=None, ge=1, le=100000)


class TokenOut(Schema):
    id: int
    name: str
    prefix: str
    created_by: UserRef | None
    created_at: datetime
    expires_at: datetime | None
    max_uses: int | None
    uses: int
    revoked_at: datetime | None
    last_used_at: datetime | None


class TokenCreated(TokenOut):
    token: str


@router.get("/agent-tokens", response_model=list[TokenOut])
def list_tokens(db: DB, _: Admin) -> list[EnrolmentToken]:
    return list(db.scalars(select(EnrolmentToken).order_by(EnrolmentToken.id.desc())).unique())


@router.post("/agent-tokens", response_model=TokenCreated, status_code=201)
def create_token(body: TokenIn, db: DB, p: Admin) -> dict:
    raw = f"{TOKEN_PREFIX}{secrets.token_urlsafe(24)}"
    tok = EnrolmentToken(
        name=body.name.strip(),
        prefix=raw[:10],
        token_hash=hash_token(raw),
        created_by_id=p.id,
        max_uses=body.max_uses,
        expires_at=desk.now() + timedelta(days=body.expires_in_days) if body.expires_in_days else None,
    )
    db.add(tok)
    db.flush()
    audit.record(db, p, "create", "enrolment_token", tok.id, f"Created enrolment token {tok.name}")
    db.commit()
    db.refresh(tok)
    return {**TokenOut.model_validate(tok).model_dump(), "token": raw}


@router.delete("/agent-tokens/{token_id}", status_code=204)
def revoke_token(token_id: int, db: DB, p: Admin) -> None:
    tok = db.get(EnrolmentToken, token_id)
    if tok is None:
        raise not_found("That token")
    if tok.revoked_at is None:
        tok.revoked_at = desk.now()
        audit.record(db, p, "revoke", "enrolment_token", tok.id, f"Revoked enrolment token {tok.name}")
        db.commit()


class AgentOut(Schema):
    id: int
    ci: CIRef
    hostname: str
    os_family: str
    agent_version: str
    enrolled_at: datetime
    last_report_at: datetime | None
    last_ip: str | None
    reports: int
    stale: bool = False


@router.get("/agents", response_model=Page[AgentOut])
def list_agents(
    db: DB, _: Staff, q: str | None = None, state: str = "all", limit: int = 100, cursor: str | None = None
) -> dict:
    stmt = select(Agent).where(Agent.revoked_at.is_(None))
    cutoff = inventory.stale_before()
    if state == "stale":
        stmt = stmt.where(or_(Agent.last_report_at.is_(None), Agent.last_report_at < cutoff))
    if q:
        stmt = stmt.where(Agent.hostname.ilike(f"%{q.strip()}%"))
    page = paginate(db, stmt.order_by(Agent.hostname), limit, cursor, AgentOut)
    page["items"] = [
        {**a.model_dump(), "stale": a.last_report_at is None or a.last_report_at < cutoff} for a in page["items"]
    ]
    return page


@router.get("/agents/summary")
def agents_summary(db: DB, _: Staff) -> dict:
    cutoff = inventory.stale_before()
    total = db.scalar(select(func.count()).select_from(Agent).where(Agent.revoked_at.is_(None))) or 0
    stale = (
        db.scalar(
            select(func.count())
            .select_from(Agent)
            .where(Agent.revoked_at.is_(None), or_(Agent.last_report_at.is_(None), Agent.last_report_at < cutoff))
        )
        or 0
    )
    by_os = dict(
        db.execute(
            select(Agent.os_family, func.count()).where(Agent.revoked_at.is_(None)).group_by(Agent.os_family)
        ).all()
    )
    devices = (
        db.scalar(
            select(func.count())
            .select_from(ConfigurationItem)
            .where(
                ConfigurationItem.ci_type.in_(("laptop", "desktop", "server", "virtual_machine")),
                ConfigurationItem.status.not_in(("retired", "disposed")),
            )
        )
        or 0
    )
    return {"agents": total, "stale": stale, "by_os": by_os, "computers": devices}


@router.delete("/agents/{agent_id}", status_code=204)
def remove_agent(agent_id: int, db: DB, p: Admin) -> None:
    a = db.get(Agent, agent_id)
    if a is None:
        raise not_found("That agent")
    a.revoked_at = desk.now()
    audit.record(db, p, "revoke", "agent", a.id, f"Removed the agent on {a.hostname}")
    db.commit()


# ---- software ------------------------------------------------------------------------------------


class SoftwareRow(Schema):
    name: str
    publisher: str | None
    devices: int
    versions: int
    product: str | None = None
    product_id: int | None = None


def _products(db: Session) -> list[Product]:
    return [p for p in db.scalars(select(Product).where(Product.match_pattern.is_not(None))) if p.match_pattern.strip()]


def _match(products: list[Product], name: str) -> Product | None:
    low = name.lower()
    for p in products:
        if p.match_pattern.lower().strip() in low:
            return p
    return None


@router.get("/software", response_model=Page[SoftwareRow])
def list_software(db: DB, _: Staff, q: str | None = None, limit: int = 100, cursor: str | None = None) -> dict:
    name = func.min(SoftwareInstall.name)
    stmt = select(
        name.label("name"),
        func.max(SoftwareInstall.publisher).label("publisher"),
        func.count(func.distinct(SoftwareInstall.ci_id)).label("devices"),
        func.count(func.distinct(SoftwareInstall.version)).label("versions"),
    ).group_by(func.lower(SoftwareInstall.name))
    if q:
        stmt = stmt.where(
            or_(SoftwareInstall.name.ilike(f"%{q.strip()}%"), SoftwareInstall.publisher.ilike(f"%{q.strip()}%"))
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    offset = _decode(cursor)
    limit = max(1, min(limit, 200))
    rows = db.execute(
        stmt.order_by(func.count(func.distinct(SoftwareInstall.ci_id)).desc(), name).offset(offset).limit(limit)
    ).all()
    prods = _products(db)
    items = []
    for r in rows:
        m = _match(prods, r.name)
        items.append(
            {
                "name": r.name,
                "publisher": r.publisher,
                "devices": r.devices,
                "versions": r.versions,
                "product": (m.name if m.name.lower().startswith(m.publisher.lower()) else f"{m.publisher} {m.name}")
                if m
                else None,
                "product_id": m.id if m else None,
            }
        )
    nxt = offset + limit
    return {"items": items, "total": total, "next_cursor": _encode(nxt) if nxt < total else None}


class InstallOut(Schema):
    ci: CIRef
    version: str
    first_seen_at: datetime
    last_seen_at: datetime


@router.get("/software/devices", response_model=list[InstallOut])
def software_devices(db: DB, _: Staff, name: str) -> list[dict]:
    rows = (
        db.execute(
            select(SoftwareInstall, ConfigurationItem)
            .join(ConfigurationItem, ConfigurationItem.id == SoftwareInstall.ci_id)
            .where(func.lower(SoftwareInstall.name) == name.lower())
            .order_by(ConfigurationItem.name)
        )
        .unique()
        .all()
    )
    return [
        {
            "ci": CIRef.model_validate(ci),
            "version": s.version,
            "first_seen_at": s.first_seen_at,
            "last_seen_at": s.last_seen_at,
        }
        for s, ci in rows
    ]


class ItemSoftware(Schema):
    name: str
    version: str
    publisher: str | None
    first_seen_at: datetime


@router.get("/items/{ci_id}/software", response_model=list[ItemSoftware])
def item_software(ci_id: int, db: DB, _: Staff) -> list[SoftwareInstall]:
    if db.get(ConfigurationItem, ci_id) is None:
        raise not_found("That item")
    return list(
        db.scalars(
            select(SoftwareInstall).where(SoftwareInstall.ci_id == ci_id).order_by(func.lower(SoftwareInstall.name))
        )
    )


# ---- licence compliance --------------------------------------------------------------------------


class ComplianceRow(Schema):
    product_id: int
    product: str
    publisher: str
    match_pattern: str
    installed_on: int
    seats: int | None  # None means a site licence: unlimited
    assigned: int
    licences: int
    state: str  # over, ok, spare, unlicensed
    gap: int


@router.get("/reports/compliance", response_model=list[ComplianceRow])
def compliance(db: DB, _: Staff) -> list[dict]:
    """Installs the agent found against the seats you pay for, per product."""
    out = []
    for p in _products(db):
        pattern = f"%{p.match_pattern.strip().lower()}%"
        installed = (
            db.scalar(
                select(func.count(func.distinct(SoftwareInstall.ci_id)))
                .join(ConfigurationItem, ConfigurationItem.id == SoftwareInstall.ci_id)
                .where(
                    func.lower(SoftwareInstall.name).like(pattern),
                    ConfigurationItem.status.not_in(("retired", "disposed")),
                )
            )
            or 0
        )
        lics = list(
            db.scalars(select(Licence).where(Licence.product_id == p.id, Licence.cancelled_at.is_(None))).unique()
        )
        site = any(lic.licence_type == "site" for lic in lics)
        seats = None if site else sum(lic.seats_total or 0 for lic in lics)
        assigned = (
            db.scalar(
                select(func.count())
                .select_from(LicenceSeat)
                .where(LicenceSeat.licence_id.in_([lic.id for lic in lics] or [0]), LicenceSeat.released_at.is_(None))
            )
            or 0
        )
        if not lics:
            state, gap = ("unlicensed", installed) if installed else ("ok", 0)
        elif seats is None:
            state, gap = "ok", 0
        elif installed > seats:
            state, gap = "over", installed - seats
        elif seats - installed >= max(2, round(seats * 0.2)):
            state, gap = "spare", seats - installed
        else:
            state, gap = "ok", 0
        out.append(
            {
                "product_id": p.id,
                "product": p.name,
                "publisher": p.publisher,
                "match_pattern": p.match_pattern,
                "installed_on": installed,
                "seats": seats,
                "assigned": assigned,
                "licences": len(lics),
                "state": state,
                "gap": gap,
            }
        )
    order = {"over": 0, "unlicensed": 1, "spare": 2, "ok": 3}
    return sorted(out, key=lambda r: (order[r["state"]], -r["gap"], r["product"]))


# ---- downloads -----------------------------------------------------------------------------------

_SAFE = re.compile(
    r"^(backroom-agent[a-z0-9_.-]*|backroom-agent-SHA256SUMS|install-(linux|macos)\.sh|install-windows\.ps1|com\.backroom\.agent\.plist)$"
)


@router.get("/agent/downloads")
def downloads() -> list[dict[str, Any]]:
    """The agent is open source, so its builds download without signing in."""
    d = get_settings().agent_dir
    if not d or not Path(d).is_dir():
        return []
    files = sorted(p for p in Path(d).iterdir() if p.is_file() and _SAFE.match(p.name))
    return [{"name": p.name, "size": p.stat().st_size} for p in files]


@router.get("/agent/downloads/{name}", include_in_schema=False)
def download(name: str) -> FileResponse:
    d = get_settings().agent_dir
    if not d or not _SAFE.match(name):
        raise not_found("That file")
    path = Path(d) / name
    if not path.is_file():
        raise not_found("That file")
    return FileResponse(path, filename=name, media_type="application/octet-stream")
