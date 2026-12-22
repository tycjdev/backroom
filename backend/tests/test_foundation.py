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


def test_login_limit_survives_changing_address(app, admin):
    from fastapi.testclient import TestClient

    def attempt(n, password):
        c = TestClient(app, client=(f"203.0.113.{n}", 1))
        return c.post("/api/v1/auth/login", json={"email": "ana@acme.test", "password": password}).status_code

    assert {attempt(n, "nope-nope-nope") for n in range(50)} == {401}
    assert attempt(99, PASSWORD) == 429


def test_login_limit_covers_many_accounts_from_one_address(anon, admin):
    for n in range(100):
        anon.post("/api/v1/auth/login", json={"email": f"user{n}@acme.test", "password": "nope-nope-nope"})
    assert anon.post("/api/v1/auth/login", json={"email": "ana@acme.test", "password": PASSWORD}).status_code == 429


def test_setup_can_add_a_starter_desk(anon):
    r = anon.post(
        "/api/v1/setup",
        json={"org_name": "Acme", "name": "Ana", "email": "ana@acme.test", "password": PASSWORD, "starter": True},
    )
    assert r.status_code == 201, r.text
    groups = anon.get("/api/v1/groups").json()
    assert [g["name"] for g in groups] == ["Service Desk"]
    assert len(anon.get("/api/v1/categories").json()) == 6
    forms = anon.get("/api/v1/catalogue").json()
    assert len(forms) == 4
    # A request made from a starter form lands with the Service Desk.
    item = next(f for f in forms if f["name"] == "Replacement accessory")
    r = anon.post(f"/api/v1/catalogue/{item['id']}/request", json={"answers": {"what": "Charger"}})
    assert r.status_code == 201, r.text


def test_audit_names_the_records_behind_ids(admin):
    dept = admin.post("/api/v1/departments", json={"name": "Finance"}).json()
    user = admin.post("/api/v1/users", json={"name": "Bea", "email": "bea@acme.test", "roles": ["employee"]}).json()
    assert admin.patch(f"/api/v1/users/{user['id']}", json={"department_id": dept["id"]}).status_code == 200
    row = admin.get("/api/v1/audit", params={"entity": "user"}).json()["items"][0]
    assert row["after"]["department_id"] == dept["id"]
    assert row["names"]["department_id"] == {str(dept["id"]): "Finance"}


def test_reset_password_from_the_server(admin, anon, monkeypatch):
    from backroom import reset_password

    monkeypatch.setattr(reset_password.getpass, "getpass", lambda _: "Another-horse-10")
    assert reset_password.main(["nobody@acme.test"]) == 1
    assert reset_password.main(["ANA@acme.test"]) == 0
    assert admin.get("/api/v1/me").status_code == 401
    r = anon.post("/api/v1/auth/login", json={"email": "ana@acme.test", "password": "Another-horse-10"})
    assert r.status_code == 200
