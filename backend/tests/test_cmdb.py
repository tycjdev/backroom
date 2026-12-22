from datetime import date, timedelta

import pytest

from tests.conftest import PASSWORD


@pytest.fixture
def setup(admin):
    m = admin.post(
        "/api/v1/models",
        json={
            "manufacturer": "Lenovo",
            "name": "ThinkPad T14",
            "ci_type": "laptop",
            "refresh_months": 36,
            "unit_cost": "68000",
        },
    ).json()
    loc = admin.post("/api/v1/locations", json={"name": "Makati HQ", "kind": "office"}).json()
    dept = admin.post("/api/v1/departments", json={"name": "Finance"}).json()
    bea = admin.post(
        "/api/v1/users",
        json={"email": "bea@acme.test", "name": "Bea Cruz", "department_id": dept["id"], "password": PASSWORD},
    ).json()
    return {"model": m, "loc": loc, "dept": dept, "bea": bea}


def _laptop(admin, setup, **kw):
    body = {
        "ci_type": "laptop",
        "tag": "LT-001",
        "serial": "PF3ABC",
        "model_id": setup["model"]["id"],
        "purchase_date": "2024-03-15",
        "purchase_cost": "65500.00",
        "warranty_end": "2027-03-15",
        **kw,
    }
    r = admin.post("/api/v1/items", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_item_defaults(admin, setup):
    ci = _laptop(admin, setup)
    assert ci["name"] == "Lenovo ThinkPad T14"
    assert ci["status"] == "in_stock"
    assert ci["refresh_due"] == "2027-03-15"  # purchase date + 36 months from the model


def test_tag_and_serial_unique_case_insensitive(admin, setup):
    _laptop(admin, setup)
    r = admin.post("/api/v1/items", json={"ci_type": "laptop", "tag": "lt-001"})
    assert r.status_code == 409 and r.json()["code"] == "tag_taken"
    r = admin.post("/api/v1/items", json={"ci_type": "laptop", "tag": "LT-002", "serial": "pf3abc"})
    assert r.status_code == 409 and r.json()["code"] == "serial_taken"


def test_model_type_must_match(admin, setup):
    r = admin.post("/api/v1/items", json={"ci_type": "server", "name": "x", "model_id": setup["model"]["id"]})
    assert r.status_code == 422


def test_services_take_no_hardware_fields(admin):
    r = admin.post("/api/v1/items", json={"ci_type": "business_service", "name": "Payroll", "criticality": "high"})
    assert r.status_code == 201 and r.json()["status"] == "in_use"
    r = admin.post("/api/v1/items", json={"ci_type": "application", "name": "ERP", "tag": "X"})
    assert r.status_code == 422


def test_checkout_checkin_history_and_ack(admin, app, setup):
    from tests.conftest import Client

    ci = _laptop(admin, setup)
    r = admin.post(f"/api/v1/items/{ci['id']}/checkout", json={"user_id": setup["bea"]["id"], "note": "New hire"})
    assert r.status_code == 201
    item = admin.get(f"/api/v1/items/{ci['id']}").json()
    assert item["status"] == "in_use" and item["owner"]["name"] == "Bea Cruz"
    assert item["department"]["name"] == "Finance"  # takes the holder's department
    # cannot check out twice
    assert admin.post(f"/api/v1/items/{ci['id']}/checkout", json={"user_id": setup["bea"]["id"]}).status_code == 409
    # can't set to in stock while checked out
    assert admin.patch(f"/api/v1/items/{ci['id']}", json={"status": "in_stock"}).status_code == 409

    bea = Client(app, base_url="http://testserver")
    bea.post("/api/v1/auth/login", json={"email": "bea@acme.test", "password": PASSWORD})
    mine = bea.get("/api/v1/me/devices").json()
    assert mine["devices"][0]["item"]["tag"] == "LT-001"
    aid = mine["devices"][0]["assignment"]["id"]
    assert bea.post(f"/api/v1/assignments/{aid}/acknowledge").json()["acknowledged_at"]
    assert bea.get(f"/api/v1/items/{ci['id']}").status_code == 200  # holder may view
    assert bea.get("/api/v1/items").status_code == 403  # but not the list

    r = admin.post(f"/api/v1/items/{ci['id']}/checkin", json={"status": "in_repair", "note": "Cracked hinge"})
    assert r.status_code == 200 and r.json()["returned_at"]
    item = admin.get(f"/api/v1/items/{ci['id']}").json()
    assert item["status"] == "in_repair" and item["owner"] is None
    hist = admin.get(f"/api/v1/items/{ci['id']}/assignments").json()
    assert len(hist) == 1 and hist[0]["return_note"] == "Cracked hinge"
    assert bea.get(f"/api/v1/items/{ci['id']}").status_code == 403
    actions = [
        e["action"]
        for e in admin.get("/api/v1/audit", params={"entity": "ci", "entity_id": str(ci["id"])}).json()["items"]
    ]
    assert actions == ["checkin", "acknowledge", "checkout", "create"]


def test_cannot_check_out_retired_or_services(admin, setup):
    ci = _laptop(admin, setup)
    admin.patch(f"/api/v1/items/{ci['id']}", json={"status": "retired"})
    assert admin.post(f"/api/v1/items/{ci['id']}/checkout", json={"user_id": setup["bea"]["id"]}).status_code == 409
    svc = admin.post("/api/v1/items", json={"ci_type": "application", "name": "ERP"}).json()
    assert admin.post(f"/api/v1/items/{svc['id']}/checkout", json={"user_id": setup["bea"]["id"]}).status_code == 409


def test_list_filters_and_search(admin, setup):
    _laptop(admin, setup)
    _laptop(admin, setup, tag="LT-002", serial="ZZ9", warranty_end="2025-01-01")
    admin.post("/api/v1/items", json={"ci_type": "server", "name": "SRV-ERP-01", "hostname": "erp01.tycjdev.local"})
    assert admin.get("/api/v1/items", params={"kind": "hardware"}).json()["total"] == 3
    assert admin.get("/api/v1/items", params={"ci_type": "server"}).json()["total"] == 1
    assert admin.get("/api/v1/items", params={"q": "erp01"}).json()["total"] == 1
    assert admin.get("/api/v1/items", params={"q": "thinkpad"}).json()["total"] == 2
    r = admin.get("/api/v1/items", params={"warranty_before": "2026-01-01"}).json()
    assert [i["tag"] for i in r["items"]] == ["LT-002"]
    r = admin.get("/api/v1/items", params={"sort": "-warranty_end", "kind": "hardware"}).json()
    assert r["items"][0]["tag"] == "LT-001"


def test_relationships_and_cycles(admin):
    app_ = admin.post("/api/v1/items", json={"ci_type": "application", "name": "Payroll"}).json()
    srv = admin.post("/api/v1/items", json={"ci_type": "server", "name": "SRV-APP-02"}).json()
    db_ = admin.post("/api/v1/items", json={"ci_type": "database", "name": "PAYDB"}).json()
    assert (
        admin.post(
            f"/api/v1/items/{app_['id']}/relationships", json={"target_id": srv["id"], "kind": "runs_on"}
        ).status_code
        == 201
    )
    assert (
        admin.post(
            f"/api/v1/items/{app_['id']}/relationships", json={"target_id": db_["id"], "kind": "depends_on"}
        ).status_code
        == 201
    )
    assert (
        admin.post(
            f"/api/v1/items/{db_['id']}/relationships", json={"target_id": srv["id"], "kind": "runs_on"}
        ).status_code
        == 201
    )
    # srv depends_on payroll would make a loop
    r = admin.post(f"/api/v1/items/{srv['id']}/relationships", json={"target_id": app_["id"], "kind": "depends_on"})
    assert r.status_code == 409 and r.json()["code"] == "cycle"
    assert (
        admin.post(
            f"/api/v1/items/{app_['id']}/relationships", json={"target_id": srv["id"], "kind": "runs_on"}
        ).status_code
        == 409
    )
    rels = admin.get(f"/api/v1/items/{srv['id']}/relationships").json()
    assert {(r["direction"], r["other"]["name"]) for r in rels} == {("in", "Payroll"), ("in", "PAYDB")}
    assert admin.delete(f"/api/v1/relationships/{rels[0]['id']}").status_code == 204
    assert len(admin.get(f"/api/v1/items/{srv['id']}/relationships").json()) == 1


def _licence(admin, **kw):
    prod = admin.post("/api/v1/products", json={"publisher": "Microsoft", "name": "Microsoft 365 E3"}).json()
    body = {
        "product_id": prod["id"],
        "name": "M365 E3 annual",
        "licence_type": "per_user",
        "billing": "annual",
        "seats_total": 2,
        "cost": "36000",
        "start_date": "2026-01-01",
        "renewal_date": "2027-01-01",
        **kw,
    }
    r = admin.post("/api/v1/licences", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_licence_seats_guard(admin, setup):
    lic = _licence(admin)
    assert lic["annual_cost"] == "36000.00"
    u2 = admin.post("/api/v1/users", json={"email": "c@acme.test", "name": "Cy"}).json()
    u3 = admin.post("/api/v1/users", json={"email": "d@acme.test", "name": "Di"}).json()
    s1 = admin.post(f"/api/v1/licences/{lic['id']}/seats", json={"user_id": setup["bea"]["id"]})
    assert s1.status_code == 201
    assert (
        admin.post(f"/api/v1/licences/{lic['id']}/seats", json={"user_id": setup["bea"]["id"]}).json()["code"]
        == "has_seat"
    )
    assert admin.post(f"/api/v1/licences/{lic['id']}/seats", json={"user_id": u2["id"]}).status_code == 201
    r = admin.post(f"/api/v1/licences/{lic['id']}/seats", json={"user_id": u3["id"]})
    assert r.status_code == 409 and r.json()["code"] == "no_seats"
    ci = _laptop(admin, setup)
    assert admin.post(f"/api/v1/licences/{lic['id']}/seats", json={"ci_id": ci["id"]}).json()["code"] == "wrong_holder"
    # can't lower total below seats in use
    body = {
        k: lic[k]
        for k in ("name", "licence_type", "billing", "cost", "start_date", "renewal_date", "auto_renew", "notes")
    }
    body["product_id"] = lic["product"]["id"]
    assert admin.put(f"/api/v1/licences/{lic['id']}", json={**body, "seats_total": 1}).json()["code"] == "seats_in_use"
    admin.delete(f"/api/v1/licences/{lic['id']}/seats/{s1.json()['id']}")
    assert admin.get(f"/api/v1/licences/{lic['id']}").json()["seats_used"] == 1
    assert admin.post(f"/api/v1/licences/{lic['id']}/seats", json={"user_id": u3["id"]}).status_code == 201
    cancelled = admin.post(f"/api/v1/licences/{lic['id']}/cancel").json()
    assert cancelled["seats_used"] == 0 and cancelled["annual_cost"] == "0"


def test_licence_validation(admin):
    prod = admin.post("/api/v1/products", json={"publisher": "Adobe", "name": "Acrobat"}).json()
    r = admin.post(
        "/api/v1/licences",
        json={"product_id": prod["id"], "name": "x", "licence_type": "per_user", "billing": "annual"},
    )
    assert r.status_code == 422  # seats required
    r = admin.post(
        "/api/v1/licences",
        json={
            "product_id": prod["id"],
            "name": "site",
            "licence_type": "site",
            "billing": "monthly",
            "seats_total": 50,
            "cost": "1000",
        },
    )
    assert r.status_code == 201 and r.json()["seats_total"] is None and r.json()["annual_cost"] == "12000.00"
    r = admin.post(
        "/api/v1/licences",
        json={
            "product_id": prod["id"],
            "name": "x",
            "licence_type": "per_user",
            "billing": "annual",
            "seats_total": 1,
            "start_date": "2026-02-01",
            "renewal_date": "2026-01-01",
        },
    )
    assert r.status_code == 422


def test_role_matrix_cmdb(make_user, admin, setup):
    emp, auditor, approver = make_user(["employee"]), make_user(["auditor"]), make_user(["approver"])
    ci = _laptop(admin, setup)
    for c in (auditor, approver):
        assert c.get("/api/v1/items").status_code == 200
        assert c.get("/api/v1/reports/costs").status_code == 200
        assert c.post("/api/v1/items", json={"ci_type": "laptop", "name": "x"}).status_code == 403
        assert c.post(f"/api/v1/items/{ci['id']}/checkout", json={"user_id": setup["bea"]["id"]}).status_code == 403
    assert emp.get("/api/v1/reports/costs").status_code == 403
    assert emp.get("/api/v1/licences").status_code == 403
    assert emp.get("/api/v1/me/devices").status_code == 200


def test_alert_scan_opens_updates_and_resolves(admin, setup, db):

    today = date.today()
    ci = _laptop(
        admin,
        setup,
        warranty_end=(today + timedelta(days=20)).isoformat(),
        purchase_date=(today - timedelta(days=30)).isoformat(),
    )
    lic = _licence(admin, renewal_date=(today + timedelta(days=60)).isoformat())
    r = admin.post("/api/v1/alerts/scan").json()
    assert r["opened"] == 2
    alerts = admin.get("/api/v1/alerts").json()
    kinds = {a["kind"] for a in alerts}
    assert kinds == {"warranty", "renewal"}
    assert admin.post("/api/v1/alerts/scan").json() == {"opened": 0, "updated": 0, "resolved": 0}
    # snooze hides it from the open list
    wid = next(a["id"] for a in alerts if a["kind"] == "warranty")
    admin.patch(f"/api/v1/alerts/{wid}", json={"action": "snooze", "snooze_days": 7})
    assert {a["kind"] for a in admin.get("/api/v1/alerts").json()} == {"renewal"}
    # renewal pushed out of the window resolves it
    body = {
        k: lic[k]
        for k in ("name", "licence_type", "billing", "cost", "seats_total", "start_date", "auto_renew", "notes")
    }
    admin.put(
        f"/api/v1/licences/{lic['id']}",
        json={**body, "product_id": lic["product"]["id"], "renewal_date": (today + timedelta(days=400)).isoformat()},
    )
    r = admin.post("/api/v1/alerts/scan").json()
    assert r["resolved"] == 1
    # retiring the laptop resolves the warranty alert too
    admin.patch(f"/api/v1/items/{ci['id']}", json={"status": "retired"})
    assert admin.post("/api/v1/alerts/scan").json()["resolved"] == 1
    assert admin.get("/api/v1/alerts", params={"status": "all"}).json()[0]["status"] == "done"


def test_scan_job_runs_from_queue(admin, setup, db):
    from backroom import jobs
    from backroom.tasks import register_all

    register_all()
    _laptop(admin, setup, warranty_end=date.today().isoformat())
    jobs.enqueue(db, "scan-alerts")
    db.commit()
    assert jobs.drain(db) == 1
    assert {a["kind"] for a in admin.get("/api/v1/alerts").json()} == {"warranty", "refresh"}


def test_money_view(admin, setup):
    _laptop(admin, setup, purchase_date="2026-03-02", purchase_cost="60000", department_id=setup["dept"]["id"])
    _licence(
        admin,
        billing="monthly",
        cost="1000",
        start_date="2026-07-01",
        renewal_date="2027-07-01",
        department_id=setup["dept"]["id"],
    )
    r = admin.get("/api/v1/reports/costs", params={"year": 2026}).json()
    assert r["hardware"] == "60000.00" and r["software"] == "6000.00" and r["total"] == "66000.00"
    assert r["by_month"][2]["hardware"] == "60000.00"
    assert r["by_month"][6]["software"] == "1000.00" and r["by_month"][5]["software"] == "0"
    assert r["by_department"][0]["department"] == "Finance"
    assert r["currency"] == "USD"
    assert admin.get("/api/v1/reports/costs", params={"year": 1800}).status_code == 422


def test_seat_waste_and_refresh_forecast(admin, setup):
    lic = _licence(admin, seats_total=10, cost="120000")
    admin.post(f"/api/v1/licences/{lic['id']}/seats", json={"user_id": setup["bea"]["id"]})
    seats = admin.get("/api/v1/reports/seat-usage").json()
    row = seats["rows"][0]
    assert row["unused"] == 9 and row["cost_per_seat"] == "12000.00" and row["wasted"] == "108000.00"
    today = date.today()
    _laptop(admin, setup, refresh_due=(today - timedelta(days=120)).isoformat())
    _laptop(admin, setup, tag="LT-9", serial="S9", refresh_due=(today + timedelta(days=100)).isoformat())
    f = admin.get("/api/v1/reports/refresh-forecast").json()
    assert f["overdue"]["count"] == 1 and f["overdue"]["cost"] == "68000.00"  # model unit cost wins
    assert sum(q["count"] for q in f["quarters"]) == 1
    assert len(f["quarters"]) == 12


def test_exports(admin, setup):
    _laptop(admin, setup)
    r = admin.get("/api/v1/exports/items.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "LT-001" in r.text and r.text.splitlines()[0].startswith("Tag,Name")
    _licence(admin)
    assert "M365 E3 annual" in admin.get("/api/v1/exports/licences.csv").text
