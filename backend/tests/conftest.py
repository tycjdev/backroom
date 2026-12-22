import os

os.environ.setdefault("BACKROOM_DATABASE_URL", "postgresql+psycopg://postgres@/backroom_test?host=/tmp")
os.environ["BACKROOM_LOG_JSON"] = "false"
os.environ["BACKROOM_LOG_LEVEL"] = "WARNING"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from backroom.api.auth_routes import reset_rate_limits  # noqa: E402
from backroom.config import get_settings  # noqa: E402
from backroom.db import Base, get_engine, session_factory  # noqa: E402

HERE = os.path.dirname(os.path.dirname(__file__))
PASSWORD = "Correct-horse-9"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("drop schema public cascade; create schema public"))
    cfg = Config(os.path.join(HERE, "alembic.ini"))
    cfg.attributes["url"] = get_settings().database_url
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _clean():
    yield
    tables = ", ".join(f'"{t.name}"' for t in reversed(Base.metadata.sorted_tables))
    with get_engine().begin() as conn:
        conn.execute(text(f"truncate {tables} restart identity cascade"))
    reset_rate_limits()


@pytest.fixture
def db():
    s = session_factory()()
    yield s
    s.close()


class Client(TestClient):
    """A test client that sends the CSRF header the way the web app does."""

    def request(self, method, url, **kw):
        if method.upper() not in ("GET", "HEAD", "OPTIONS"):
            csrf = self.cookies.get("backroom_csrf")
            if csrf:
                headers = dict(kw.get("headers") or {})
                headers.setdefault("x-csrf-token", csrf)
                kw["headers"] = headers
        return super().request(method, url, **kw)


@pytest.fixture
def app():
    from backroom.main import create_app

    return create_app()


@pytest.fixture
def anon(app):
    return Client(app, base_url="http://testserver")


@pytest.fixture
def admin(app):
    c = Client(app, base_url="http://testserver")
    r = c.post(
        "/api/v1/setup",
        json={"org_name": "Acme Manila", "name": "Ana Admin", "email": "ana@acme.test", "password": PASSWORD},
    )
    assert r.status_code == 201, r.text
    return c


@pytest.fixture
def make_user(app, admin):
    def _make(roles: list[str], email: str | None = None, name: str | None = None) -> Client:
        email = email or f"{'-'.join(roles) or 'none'}-{os.urandom(3).hex()}@acme.test"
        r = admin.post(
            "/api/v1/users",
            json={"email": email, "name": name or email.split("@")[0], "roles": roles, "password": PASSWORD},
        )
        assert r.status_code == 201, r.text
        c = Client(app, base_url="http://testserver")
        r = c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        c.user = r.json()
        return c

    return _make
