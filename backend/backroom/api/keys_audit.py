from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backroom.api.common import Page, Schema, paginate
from backroom.api.schemas_core import UserRef
from backroom.auth import DB, Principal, require
from backroom.errors import Problem, not_found
from backroom.models import (
    ApiKey,
    AuditLog,
    Category,
    ConfigurationItem,
    Department,
    Group,
    Licence,
    Location,
    Model,
    Product,
    Ticket,
    User,
    Vendor,
)
from backroom.models import Problem as ProblemRecord
from backroom.security import hash_token, new_api_key
from backroom.services import audit

router = APIRouter(tags=["platform"])

# Fields in the log that hold another record's id.
_REFS: dict[str, Any] = {
    "assignee_id": User,
    "owner_id": User,
    "requester_id": User,
    "user_id": User,
    "department_id": Department,
    "group_id": Group,
    "default_group_id": Group,
    "category_id": Category,
    "location_id": Location,
    "vendor_id": Vendor,
    "model_id": Model,
    "product_id": Product,
    "ci_id": ConfigurationItem,
    "licence_id": Licence,
    "problem_id": ProblemRecord,
    "merged_into_id": Ticket,
}
KeyHolder = Annotated[Principal, Depends(require("agent", "auditor"))]
AuditReader = Annotated[Principal, Depends(require("agent", "auditor"))]


class ApiKeyOut(Schema):
    id: int
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str = Field(description="Shown once. Store it somewhere safe.")


class ApiKeyIn(Schema):
    name: str = Field(min_length=1, max_length=120)


@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_keys(db: DB, p: KeyHolder) -> list[ApiKey]:
    return list(db.scalars(select(ApiKey).where(ApiKey.user_id == p.id).order_by(ApiKey.created_at.desc())))


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
def create_key(body: ApiKeyIn, db: DB, p: KeyHolder) -> dict:
    if p.via == "api_key":
        raise Problem(403, "Create API keys while signed in, not with another key.", code="forbidden")
    full, prefix = new_api_key()
    key = ApiKey(user_id=p.id, name=body.name.strip(), prefix=prefix, key_hash=hash_token(full))
    db.add(key)
    db.flush()
    audit.record(db, p, "create", "api_key", key.id, f"Created API key {key.name} ({prefix})")
    db.commit()
    return {**ApiKeyOut.model_validate(key).model_dump(), "key": full}


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_key(key_id: int, db: DB, p: KeyHolder) -> None:
    key = db.get(ApiKey, key_id)
    if key is None or (key.user_id != p.id and not p.has("admin")):
        raise not_found("That API key")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        audit.record(db, p, "revoke", "api_key", key.id, f"Revoked API key {key.name} ({key.prefix})")
        db.commit()


class AuditOut(Schema):
    id: int
    at: datetime
    actor: UserRef | None = None
    actor_type: str
    action: str
    entity: str
    entity_id: str | None
    summary: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    request_id: str | None
    names: dict[str, dict[str, str]] = Field(
        default_factory=dict, description="Readable names for the ids in before and after, by field."
    )


def _label(row: Any) -> str:
    """What a person would call a record: a ticket by its number, everything else by its name."""
    return getattr(row, "ref", None) or getattr(row, "name", None) or getattr(row, "title", None) or f"#{row.id}"


def _names(db: Session, rows: list[Any]) -> list[dict[str, dict[str, str]]]:
    """Looks up every id mentioned on a page of the log, one query per kind of record."""
    wanted: dict[Any, set[int]] = {}
    per_row: list[dict[str, set[int]]] = []
    for r in rows:
        found: dict[str, set[int]] = {}
        for side in (r.before, r.after):
            for field, value in (side or {}).items():
                if field in _REFS and isinstance(value, int):
                    found.setdefault(field, set()).add(value)
                    wanted.setdefault(_REFS[field], set()).add(value)
        per_row.append(found)
    known = {
        model: {x.id: _label(x) for x in db.scalars(select(model).where(model.id.in_(ids))).unique()}
        for model, ids in wanted.items()
    }
    return [
        {f: {str(i): known[_REFS[f]].get(i, f"#{i} (deleted)") for i in ids} for f, ids in found.items()}
        for found in per_row
    ]


@router.get("/audit", response_model=Page[AuditOut])
def list_audit(
    db: DB,
    _: AuditReader,
    entity: str | None = None,
    entity_id: str | None = None,
    actor_id: int | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    stmt = select(AuditLog).order_by(AuditLog.id.desc())
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    page = paginate(db, stmt, limit, cursor, _AuditRow)
    ids = {r.actor_id for r in page["items"] if r.actor_id}
    people = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    page["items"] = [
        AuditOut(
            **r.model_dump(exclude={"actor_id"}),
            actor=UserRef.model_validate(people[r.actor_id]) if r.actor_id in people else None,
            names=names,
        )
        for r, names in zip(page["items"], _names(db, page["items"]), strict=True)
    ]
    return page


class _AuditRow(Schema):
    id: int
    at: datetime
    actor_id: int | None
    actor_type: str
    action: str
    entity: str
    entity_id: str | None
    summary: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    request_id: str | None
