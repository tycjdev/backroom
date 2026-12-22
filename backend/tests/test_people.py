from tests.conftest import PASSWORD


def test_admin_creates_user_and_audit_has_no_secrets(admin):
    r = admin.post(
        "/api/v1/users", json={"email": "Ben@acme.test", "name": "Ben", "roles": ["agent"], "password": PASSWORD}
    )
    assert r.status_code == 201
    uid = r.json()["id"]
    entries = admin.get("/api/v1/audit", params={"entity": "user", "entity_id": str(uid)}).json()["items"]
    assert entries[0]["action"] == "create"
    assert "password_hash" not in entries[0]["after"]
    assert entries[0]["actor"]["name"] == "Ana Admin"


def test_duplicate_email_case_insensitive(admin):
    admin.post("/api/v1/users", json={"email": "ben@acme.test", "name": "Ben"})
    r = admin.post("/api/v1/users", json={"email": "BEN@acme.test", "name": "Ben 2"})
    assert r.status_code == 409 and r.json()["code"] == "email_taken"


def test_unknown_role_rejected(admin):
    r = admin.post("/api/v1/users", json={"email": "x@acme.test", "name": "X", "roles": ["god"]})
    assert r.status_code == 422


def test_role_matrix_for_people(make_user):
    emp = make_user(["employee"])
    agent = make_user(["agent"])
    auditor = make_user(["auditor"])
    assert emp.get("/api/v1/users").status_code == 403
    assert agent.get("/api/v1/users").status_code == 200
    assert auditor.get("/api/v1/users").status_code == 200
    assert agent.post("/api/v1/users", json={"email": "z@acme.test", "name": "Z"}).status_code == 403
    assert auditor.post("/api/v1/departments", json={"name": "Ops"}).status_code == 403
    # employees can see themselves but not others
    assert emp.get(f"/api/v1/users/{emp.user['id']}").status_code == 200
    assert emp.get(f"/api/v1/users/{agent.user['id']}").status_code == 403
    assert emp.get("/api/v1/people/search", params={"q": "agent"}).status_code == 200


def test_cannot_remove_last_admin_or_self(admin):
    me = admin.get("/api/v1/me").json()
    r = admin.patch(f"/api/v1/users/{me['id']}", json={"roles": ["agent"]})
    assert r.status_code == 409 and r.json()["code"] == "self_demote"
    r = admin.patch(f"/api/v1/users/{me['id']}", json={"is_active": False})
    assert r.status_code == 409


def test_deactivate_user_ends_sessions(admin, make_user):
    agent = make_user(["agent"])
    assert agent.get("/api/v1/me").status_code == 200
    r = admin.patch(f"/api/v1/users/{agent.user['id']}", json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert agent.get("/api/v1/me").status_code == 401


def test_user_list_paging_and_search(admin):
    for i in range(7):
        admin.post("/api/v1/users", json={"email": f"p{i}@acme.test", "name": f"Person {i}"})
    page1 = admin.get("/api/v1/users", params={"limit": 5}).json()
    assert page1["total"] == 8 and len(page1["items"]) == 5 and page1["next_cursor"]
    page2 = admin.get("/api/v1/users", params={"limit": 5, "cursor": page1["next_cursor"]}).json()
    assert len(page2["items"]) == 3 and page2["next_cursor"] is None
    names = [u["name"] for u in page1["items"] + page2["items"]]
    assert names == sorted(names)
    assert admin.get("/api/v1/users", params={"q": "person 3"}).json()["total"] == 1
    assert admin.get("/api/v1/users", params={"cursor": "!!"}).status_code == 400


def test_departments_crud(admin):
    r = admin.post("/api/v1/departments", json={"name": "Finance", "cost_centre": "FIN-100"})
    assert r.status_code == 201
    dep = r.json()
    assert admin.post("/api/v1/departments", json={"name": "finance"}).status_code == 409
    u = admin.post("/api/v1/users", json={"email": "f@acme.test", "name": "F", "department_id": dep["id"]}).json()
    assert u["department"]["name"] == "Finance"
    listed = admin.get("/api/v1/departments").json()
    assert listed[0]["people"] == 1
    assert admin.delete(f"/api/v1/departments/{dep['id']}").status_code == 409
    admin.patch(f"/api/v1/users/{u['id']}", json={"department_id": None})
    assert admin.delete(f"/api/v1/departments/{dep['id']}").status_code == 204
    assert (
        admin.post("/api/v1/users", json={"email": "g@acme.test", "name": "G", "department_id": 999}).status_code == 422
    )


def test_groups_with_members(admin):
    a = admin.post("/api/v1/users", json={"email": "a1@acme.test", "name": "Alpha", "roles": ["agent"]}).json()
    b = admin.post("/api/v1/users", json={"email": "b1@acme.test", "name": "Bravo", "roles": ["agent"]}).json()
    r = admin.post("/api/v1/groups", json={"name": "Service Desk", "member_ids": [b["id"], a["id"], a["id"]]})
    assert r.status_code == 201
    g = r.json()
    assert [m["name"] for m in g["members"]] == ["Alpha", "Bravo"]
    r = admin.patch(f"/api/v1/groups/{g['id']}", json={"name": "Service Desk", "member_ids": [a["id"]]})
    assert [m["name"] for m in r.json()["members"]] == ["Alpha"]
    log = admin.get("/api/v1/audit", params={"entity": "group"}).json()["items"]
    assert log[0]["before"]["member_ids"] == [a["id"], b["id"]] and log[0]["after"]["member_ids"] == [a["id"]]
    assert admin.post("/api/v1/groups", json={"name": "x", "member_ids": [9999]}).status_code == 422


def test_api_keys(admin, app, make_user):
    from tests.conftest import Client

    r = admin.post("/api/v1/api-keys", json={"name": "Inventory script"})
    assert r.status_code == 201
    key = r.json()["key"]
    assert key.startswith("bkr_")
    assert "key" not in admin.get("/api/v1/api-keys").json()[0]
    bot = Client(app, base_url="http://testserver")
    h = {"authorization": f"Bearer {key}"}
    assert bot.get("/api/v1/me", headers=h).json()["email"] == "ana@acme.test"
    # API keys don't need CSRF tokens and can't mint more keys
    assert bot.post("/api/v1/departments", json={"name": "Ops"}, headers=h).status_code == 201
    assert bot.post("/api/v1/api-keys", json={"name": "x"}, headers=h).status_code == 403
    assert bot.get("/api/v1/me", headers={"authorization": "Bearer bkr_nope"}).status_code == 401
    admin.delete(f"/api/v1/api-keys/{r.json()['id']}")
    assert bot.get("/api/v1/me", headers=h).status_code == 401
    emp = make_user(["employee"])
    assert emp.post("/api/v1/api-keys", json={"name": "x"}).status_code == 403
