from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from backroom.context import request_id_var
from backroom.models import AuditLog

# Never written to the audit trail.
_HIDDEN = {"password_hash", "key_hash", "token_hash", "token"}


def _plain(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    return value


def snapshot(obj: Any, fields: list[str] | None = None) -> dict[str, Any]:
    mapper = inspect(obj).mapper
    names = fields or [c.key for c in mapper.column_attrs]
    return {n: _plain(getattr(obj, n)) for n in names if n not in _HIDDEN and n not in ("created_at", "updated_at")}


def diff(before: dict[str, Any], after: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    keys = [k for k in after if before.get(k) != after.get(k)]
    return {k: before.get(k) for k in keys}, {k: after[k] for k in keys}


def record(
    db: Session,
    actor: Any,
    action: str,
    entity: str,
    entity_id: Any,
    summary: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    """Adds an audit row in the caller's transaction, so it commits or rolls back with the change."""
    if actor is None:
        actor_id, actor_type = None, "system"
    elif isinstance(actor, str):
        actor_id, actor_type = None, actor
    else:
        actor_id, actor_type = actor.id, getattr(actor, "via", "user")
        if actor_type == "session":
            actor_type = "user"
    db.add(
        AuditLog(
            actor_id=actor_id,
            actor_type=actor_type,
            action=action,
            entity=entity,
            entity_id=None if entity_id is None else str(entity_id),
            summary=summary[:300],
            before=before or None,
            after=after or None,
            request_id=request_id_var.get(),
        )
    )
