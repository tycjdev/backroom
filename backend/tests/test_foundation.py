from tests.conftest import PASSWORD


def test_setup_flow(anon):
    r = anon.get("/api/v1/setup/status")
    assert r.json()["needs_setup"] is True
    r = anon.post(
        "/api/v1/setup", json={"org_name": "Acme", "name": "Ana", "email": "Ana@Acme.test", "password": PASSWORD}
    )
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "ana@acme.test"
    assert body["roles"] == ["admin", "agent"]
    assert anon.get("/api/v1/me").status_code == 200
    assert anon.get("/api/v1/setup/status").json()["needs_setup"] is False
    assert anon.get("/api/v1/setup/status").json()["org_name"] == "Acme"


def test_setup_only_once(admin, app):
    from tests.conftest import Client

    other = Client(app, base_url="http://testserver")
    r = other.post("/api/v1/setup", json={"org_name": "X", "name": "Eve", "email": "eve@x.test", "password": PASSWORD})
    assert r.status_code == 409
    assert r.json()["code"] == "already_setup"


def test_setup_rejects_weak_password(anon):
    r = anon.post("/api/v1/setup", json={"org_name": "A", "name": "A", "email": "a@a.test", "password": "short"})
    assert r.status_code == 422
    assert r.json()["errors"][0]["field"] == "password"


def test_problem_details_shape(anon):
    r = anon.get("/api/v1/me")
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["status"] == 401 and body["code"] == "unauthenticated"
    assert body["request_id"] == r.headers["x-request-id"]


def test_validation_errors_name_fields(admin):
    r = admin.post("/api/v1/users", json={"email": "not-an-email", "name": ""})
    assert r.status_code == 422
    fields = {e["field"] for e in r.json()["errors"]}
    assert {"email", "name"} <= fields


def test_login_logout_and_bad_password(admin, anon):
    r = anon.post("/api/v1/auth/login", json={"email": "ana@acme.test", "password": "wrong-password"})
    assert r.status_code == 401 and r.json()["code"] == "bad_credentials"
    r = anon.post("/api/v1/auth/login", json={"email": "ANA@acme.test", "password": PASSWORD})
    assert r.status_code == 200
    assert anon.get("/api/v1/me").json()["name"] == "Ana Admin"
    assert anon.post("/api/v1/auth/logout").status_code == 204
    assert anon.get("/api/v1/me").status_code == 401


def test_login_rate_limit(admin, anon):
    for _ in range(10):
        anon.post("/api/v1/auth/login", json={"email": "ana@acme.test", "password": "nope-nope-nope"})
    r = anon.post("/api/v1/auth/login", json={"email": "ana@acme.test", "password": PASSWORD})
    assert r.status_code == 429


def test_csrf_required_for_cookie_writes(admin, app):
    from fastapi.testclient import TestClient

    r = admin.post("/api/v1/departments", json={"name": "Finance"}, headers={"x-csrf-token": "forged"})
    assert r.status_code == 403 and r.json()["code"] == "csrf"
    plain = TestClient(app, base_url="http://testserver", cookies=dict(admin.cookies))
    r = plain.post("/api/v1/departments", json={"name": "Finance"})
    assert r.status_code == 403 and r.json()["code"] == "csrf"
    assert plain.get("/api/v1/departments").status_code == 200


def test_session_cookie_flags(anon):
    r = anon.post("/api/v1/setup", json={"org_name": "A", "name": "A", "email": "a@a.test", "password": PASSWORD})
    cookie = [h for h in r.headers.get_list("set-cookie") if h.startswith("backroom_session=")][0].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_change_own_password_signs_out_other_sessions(admin, app):
    from tests.conftest import Client

    second = Client(app, base_url="http://testserver")
    assert second.post("/api/v1/auth/login", json={"email": "ana@acme.test", "password": PASSWORD}).status_code == 200
    r = admin.patch("/api/v1/me", json={"current_password": "wrong", "new_password": "New-password-1"})
    assert r.status_code == 422
    r = admin.patch("/api/v1/me", json={"current_password": PASSWORD, "new_password": "New-password-1"})
    assert r.status_code == 200
    assert admin.get("/api/v1/me").status_code == 200
    assert second.get("/api/v1/me").status_code == 401


def test_health_and_ready(anon):
    assert anon.get("/health").json()["status"] == "ok"
    assert anon.get("/api/v1/ready").json()["status"] == "ready"


def test_settings(admin, make_user):
    assert admin.get("/api/v1/settings").json()["currency"] == "PHP"
    r = admin.patch("/api/v1/settings", json={"currency": "usd", "alert_lead_days": [7, 30, 30]})
    assert r.json()["currency"] == "USD" and r.json()["alert_lead_days"] == [30, 7]
    assert admin.patch("/api/v1/settings", json={"timezone": "Mars/Base"}).status_code == 422
    emp = make_user(["employee"])
    assert emp.patch("/api/v1/settings", json={"currency": "EUR"}).status_code == 403
    audit = admin.get("/api/v1/audit", params={"entity": "settings"}).json()["items"]
    assert audit[0]["after"]["currency"] == "USD"


def test_session_endpoint_never_401(anon, admin):
    assert anon.get("/api/v1/auth/session").json() == {"user": None}
    assert admin.get("/api/v1/auth/session").json()["user"]["email"] == "ana@acme.test"
