import base64
import re
from typing import Annotated, Generic, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from backroom.errors import Problem

T = TypeVar("T")


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):  # noqa: UP046  (pydantic generic)
    items: list[T]
    total: int
    next_cursor: str | None = None


def _decode(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        value = int(base64.urlsafe_b64decode(cursor.encode()).decode())
    except Exception as exc:
        raise Problem(400, "The page cursor is not valid.", code="bad_cursor") from exc
    if value < 0:
        raise Problem(400, "The page cursor is not valid.", code="bad_cursor")
    return value


def _encode(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode()


def paginate(db: Session, stmt: Select, limit: int, cursor: str | None, schema: type[BaseModel]) -> dict:
    """Offset paging behind an opaque cursor. Callers give the statement a stable ORDER BY."""
    limit = max(1, min(limit, 200))
    offset = _decode(cursor)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(stmt.offset(offset).limit(limit)).unique().all()
    nxt = offset + limit
    return {
        "items": [schema.model_validate(r) for r in rows],
        "total": total,
        "next_cursor": _encode(nxt) if nxt < total else None,
    }


_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?"
_EMAIL = re.compile(rf"^[^@\s]{{1,64}}@{_LABEL}(?:\.{_LABEL})+$")


def _check_email(v: str) -> str:
    v = v.strip()
    if len(v) > 254 or not _EMAIL.match(v):
        raise ValueError("Enter a valid email address")
    return v.lower()


# Internal domains such as corp.local are common in IT teams, so special-use names are allowed.
Email = Annotated[str, AfterValidator(_check_email)]
