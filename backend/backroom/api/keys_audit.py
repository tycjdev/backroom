from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select

from backroom.api.common import Page, Schema, paginate
from backroom.api.schemas_core import UserRef
from backroom.auth import DB, Principal, require
from backroom.errors import Problem, not_found
from backroom.models import ApiKey, AuditLog
from backroom.security import hash_token, new_api_key
from backroom.services import audit

router = APIRouter(tags=["platform"])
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
    from backroom.models import User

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
        )
        for r in page["items"]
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
