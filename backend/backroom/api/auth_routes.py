import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import delete, func, select

from backroom.api.common import Email, Schema
from backroom.api.schemas_core import UserOut
from backroom.auth import DB, CurrentUser, Principal, optional_principal
from backroom.errors import Problem
from backroom.models import User, UserSession
from backroom.security import hash_password, needs_rehash, password_problem, verify_password
from backroom.services import audit
from backroom.services.sessions import end_session, start_session

router = APIRouter(tags=["auth"])

_WINDOW = 15 * 60
_MAX_ATTEMPTS = 10  # one account from one address
_MAX_PER_ACCOUNT = 50  # one account from anywhere, so changing address doesn't buy unlimited guesses
_MAX_PER_ADDRESS = 100  # one address across all accounts
_MAX_KEYS = 10_000
_attempts: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()


def _limited(key: str, limit: int = _MAX_ATTEMPTS) -> bool:
    now = time.monotonic()
    with _lock:
        q = _attempts.get(key)
        if q is None:
            return False
        while q and now - q[0] > _WINDOW:
            q.popleft()
        return len(q) >= limit


def _fail(key: str) -> None:
    now = time.monotonic()
    with _lock:
        if len(_attempts) > _MAX_KEYS:
            for k in [k for k, q in _attempts.items() if not q or now - q[-1] > _WINDOW]:
                del _attempts[k]
        _attempts[key].append(now)


def _clear(key: str) -> None:
    with _lock:
        _attempts.pop(key, None)


def reset_rate_limits() -> None:
    with _lock:
        _attempts.clear()


class LoginIn(Schema):
    email: Email
    password: str = Field(min_length=1, max_length=500)


@router.post("/auth/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, db: DB) -> User:
    email = body.email.lower()
    address = request.client.host if request.client else "-"
    key, account, source = f"{email}|{address}", f"account|{email}", f"address|{address}"
    if _limited(key) or _limited(account, _MAX_PER_ACCOUNT) or _limited(source, _MAX_PER_ADDRESS):
        raise Problem(429, "Too many failed sign-ins. Wait 15 minutes and try again.", code="rate_limited")
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        for k in (key, account, source):
            _fail(k)
        raise Problem(401, "That email and password don't match.", code="bad_credentials")
    _clear(key)
    _clear(account)
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_login_at = datetime.now(UTC)
    start_session(db, user, response, request)
    db.commit()
    return user


@router.post("/auth/logout", status_code=204)
def logout(p: CurrentUser, response: Response, db: DB) -> Response:
    if p.session_id is not None:
        db.execute(delete(UserSession).where(UserSession.id == p.session_id))
        db.commit()
    response.status_code = 204
    end_session(response)
    return response


class SessionOut(Schema):
    user: UserOut | None


@router.get("/auth/session", response_model=SessionOut)
def session_info(p: Annotated[Principal | None, Depends(optional_principal)]) -> dict:
    """Who is signed in, without a 401 when nobody is. The web app calls this on load."""
    return {"user": p.user if p else None}


@router.get("/me", response_model=UserOut)
def me(p: CurrentUser) -> User:
    return p.user


class MeUpdate(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    title: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    current_password: str | None = None
    new_password: str | None = None


@router.patch("/me", response_model=UserOut)
def update_me(body: MeUpdate, p: CurrentUser, db: DB) -> User:
    user = db.get(User, p.id)
    assert user is not None
    before = audit.snapshot(user)
    for field in ("name", "title", "phone"):
        value = getattr(body, field)
        if value is not None:
            clean = value.strip()
            setattr(user, field, clean if field == "name" else (clean or None))
    if body.new_password is not None:
        if not verify_password(body.current_password or "", user.password_hash):
            raise Problem(
                422,
                "Your current password is not right.",
                code="bad_password",
                errors=[{"field": "current_password", "message": "Not your current password"}],
            )
        if msg := password_problem(body.new_password):
            raise Problem(422, msg, code="weak_password", errors=[{"field": "new_password", "message": msg}])
        user.password_hash = hash_password(body.new_password)
        # Sign out every other session.
        db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.id != (p.session_id or -1)))
    db.flush()
    b, a = audit.diff(before, audit.snapshot(user))
    if body.new_password is not None:
        a["password"] = "changed"
    if a:
        audit.record(db, p, "update", "user", user.id, f"{user.name} updated their profile", b, a)
    db.commit()
    return user
