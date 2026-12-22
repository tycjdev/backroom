import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Request, Response
from sqlalchemy.orm import Session

from backroom.auth import CSRF_COOKIE, SESSION_COOKIE
from backroom.config import get_settings
from backroom.models import User, UserSession
from backroom.security import hash_token, new_token


def start_session(db: Session, user: User, response: Response, request: Request | None) -> UserSession:
    settings = get_settings()
    token = new_token()
    now = datetime.now(UTC)
    sess = UserSession(
        token_hash=hash_token(token),
        user_id=user.id,
        expires_at=now + timedelta(days=settings.session_days),
        last_seen_at=now,
        user_agent=(request.headers.get("user-agent", "")[:300] if request else None),
        ip=(request.client.host if request and request.client else None),
    )
    db.add(sess)
    max_age = settings.session_days * 86400
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        secrets.token_urlsafe(24),
        max_age=max_age,
        httponly=False,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    return sess


def end_session(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
