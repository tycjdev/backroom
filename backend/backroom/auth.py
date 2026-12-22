"""Who is calling: a signed-in person (session cookie) or a script (API key)."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backroom.db import get_db
from backroom.errors import Problem
from backroom.models import ApiKey, User, UserSession
from backroom.security import API_KEY_PREFIX, hash_token

SESSION_COOKIE = "backroom_session"
CSRF_COOKIE = "backroom_csrf"
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
STAFF = ("admin", "agent", "approver", "auditor")


@dataclass
class Principal:
    user: User
    via: str  # "session" or "api_key"
    api_key_id: int | None = None
    session_id: int | None = None

    @property
    def id(self) -> int:
        return self.user.id

    def has(self, *roles: str) -> bool:
        return self.user.has_role(*roles)


def _now() -> datetime:
    return datetime.now(UTC)


def resolve_principal(request: Request, db: Session) -> Principal | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if not token.startswith(API_KEY_PREFIX):
            raise Problem(401, "That token is not a Backroom API key.", code="bad_token")
        key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_token(token)))
        if key is None or key.revoked_at is not None:
            raise Problem(401, "That API key is not valid or was revoked.", code="bad_token")
        user = db.get(User, key.user_id)
        if user is None or not user.is_active:
            raise Problem(401, "The API key's owner is deactivated.", code="bad_token")
        now = _now()
        if key.last_used_at is None or now - key.last_used_at > timedelta(minutes=5):
            db.execute(update(ApiKey).where(ApiKey.id == key.id).values(last_used_at=now))
            db.commit()
        return Principal(user=user, via="api_key", api_key_id=key.id)

    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    now = _now()
    if sess is None or sess.expires_at <= now:
        return None
    user = db.get(User, sess.user_id)
    if user is None or not user.is_active:
        return None
    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER)
        if not sent or sent != request.cookies.get(CSRF_COOKIE):
            raise Problem(403, "The security token is missing. Reload the page and try again.", code="csrf")
    if now - sess.last_seen_at > timedelta(minutes=5):
        db.execute(update(UserSession).where(UserSession.id == sess.id).values(last_seen_at=now))
        db.commit()
    return Principal(user=user, via="session", session_id=sess.id)


def optional_principal(request: Request, db: Annotated[Session, Depends(get_db)]) -> Principal | None:
    p = resolve_principal(request, db)
    request.state.user_id = p.id if p else None
    return p


def current(p: Annotated[Principal | None, Depends(optional_principal)]) -> Principal:
    if p is None:
        raise Problem(401, "Sign in to continue.", code="unauthenticated")
    return p


def require(*roles: str):
    """Dependency that allows any of the given roles. Admins are always allowed."""

    def dep(p: Annotated[Principal, Depends(current)]) -> Principal:
        if not p.has("admin", *roles):
            raise Problem(403, "Your role can't do this.", code="forbidden")
        return p

    return dep


CurrentUser = Annotated[Principal, Depends(current)]
DB = Annotated[Session, Depends(get_db)]
