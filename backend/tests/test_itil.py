from datetime import UTC, datetime, timedelta

import pytest

API = "/api/v1"


def iso(dt):
    return dt.isoformat()


@pytest.fixture
def world(admin, make_user):
    agent = make_user(["agent"], "sam@acme.test", "Sam Santos")
    agent2 = make_user(["agent"], "olu@acme.test", "Olu Reyes")
    cab = make_user(["approver"], "cora@acme.test", "Cora Diaz")
    cab2 = make_user(["approver"], "dan@acme.test", "Dan Ong")
    emp = make_user(["employee"], "bea@acme.test", "Bea Cruz")

    def item(**kw):
        r = admin.post(f"{API}/items", json=kw)
        assert r.status_code == 201, r.text
        return r.json()

    db_server = item(ci_type="server", name="SRV-DB-01")
    app_server = item(ci_type="server", name="SRV-APP-01")
    erp = item(ci_type="application", name="ERP", criticality="critical")
    payroll = item(ci_type="business_service", name="Payroll", criticality="high")
    web = item(ci_type="application", name="Intranet")
    for src, dst, kind in (
        (erp, app_server, "runs_on"),
        (erp, db_server, "depends_on"),
        (payroll, erp, "depends_on"),
        (web, app_server, "runs_on"),
    ):
        r = admin.post(f"{API}/items/{src['id']}/relationships", json={"target_id": dst["id"], "kind": kind})
        assert r.status_code == 201, r.text
    return dict(
        agent=agent,
        agent2=agent2,
        cab=cab,
        cab2=cab2,
        emp=emp,
        db=db_server,
        app=app_server,
        erp=erp,
        payroll=payroll,
        web=web,
    )


def _incident(client, title="ERP is slow", **kw):
    r = client.post(f"{API}/tickets", json={"title": title, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_impact_graph(world):
    r = world["agent"].get(f"{API}/items/{world['db']['id']}/impact")
    assert r.status_code == 200, r.text
    depth = {n["name"]: n["depth"] for n in r.json()["nodes"]}
    assert depth == {"SRV-DB-01": 0, "ERP": 1, "Payroll": 2}
    r = world["agent"].get(f"{API}/items/{world['erp']['id']}/impact").json()
    depth = {n["name"]: n["depth"] for n in r["nodes"]}
    assert depth["SRV-DB-01"] == -1 and depth["SRV-APP-01"] == -1 and depth["Payroll"] == 1
    assert "Intranet" not in depth  # shares a server but doesn't rely on ERP


def test_problem_lifecycle(world):
    agent, emp = world["agent"], world["emp"]
    a = _incident(emp, ci_id=None)
    b = _incident(emp, title="ERP timing out again")
    r = agent.post(f"{API}/tickets/{a['number']}/problem")
    assert r.status_code == 201, r.text
    prb = r.json()
    assert prb["ref"].startswith("PRB-") and prb["incident_count"] == 1 and prb["status"] == "investigating"
    assert agent.post(f"{API}/tickets/{a['number']}/problem").status_code == 409
    agent.post(f"{API}/problems/{prb['number']}/incidents", json={"ticket_numbers": [b["number"]]})
    r = agent.patch(f"{API}/problems/{prb['number']}", json={"status": "known_error"})
    assert r.status_code == 422 and r.json()["code"] == "workaround_required"
    r = agent.patch(
        f"{API}/problems/{prb['number']}",
        json={
            "workaround": "Run the report after 6 PM.",
            "status": "known_error",
            "root_cause": "Missing index on the ledger.",
        },
    )
    assert r.status_code == 200 and r.json()["status"] == "known_error"
    # the incident shows the known error and its workaround
    t = agent.get(f"{API}/tickets/{a['number']}").json()
    assert t["problem"]["status"] == "known_error" and t["problem"]["workaround"] == "Run the report after 6 PM."
    r = agent.post(f"{API}/problems/{prb['number']}/publish-workaround")
    assert r.json()["kb_article_id"]
    r = agent.post(f"{API}/problems/{prb['number']}/resolve", json={"fix": "Added the index in CHG-201."})
    assert r.status_code == 200 and r.json()["status"] == "resolved"
    for n in (a["number"], b["number"]):
        t = agent.get(f"{API}/tickets/{n}").json()
        assert t["status"] == "resolved" and t["resolution_code"] == "fixed"
    kinds = [x["kind"] for x in agent.get(f"{API}/problems/{prb['number']}/activity").json()]
    assert "resolved" in kinds and "linked" in kinds
    assert emp.get(f"{API}/problems").status_code == 403


def test_requests_dont_link_to_problems(world, admin):
    req = world["agent"].post(f"{API}/tickets", json={"title": "Need a mouse", "ticket_type": "request"}).json()
    prb = world["agent"].post(f"{API}/problems", json={"title": "Mice keep breaking"}).json()
    r = world["agent"].post(f"{API}/problems/{prb['number']}/incidents", json={"ticket_numbers": [req["number"]]})
    assert r.status_code == 422 and r.json()["code"] == "not_incident"


def _change(world, **kw):
    start = datetime.now(UTC) + timedelta(days=2)
    body = {
        "title": "Add index to ERP ledger",
        "plan": "Create the index concurrently.",
        "backout": "Drop the index.",
        "planned_start": iso(start),
        "planned_end": iso(start + timedelta(hours=1)),
        "ci_ids": [world["db"]["id"]],
        "assignee_id": world["agent"].user["id"],
        **kw,
    }
    r = world["agent"].post(f"{API}/changes", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_change_needs_all_approvals(world):
    ch = _change(world)
    assert ch["ref"].startswith("CHG-") and ch["status"] == "draft"
    r = world["agent"].post(f"{API}/changes/{ch['number']}/submit", json={"approver_ids": []})
    assert r.status_code == 422
    # people working on the change can't approve it
    r = world["agent"].post(f"{API}/changes/{ch['number']}/submit", json={"approver_ids": [world["agent"].user["id"]]})
    assert r.status_code == 422
    ids = [world["cab"].user["id"], world["cab2"].user["id"]]
    r = world["agent"].post(f"{API}/changes/{ch['number']}/submit", json={"approver_ids": ids})
    assert r.status_code == 200 and r.json()["status"] == "awaiting_approval"
    assert len(world["cab"].get(f"{API}/me/approvals").json()) == 1
    assert (
        world["agent2"].post(f"{API}/changes/{ch['number']}/decide", json={"decision": "approved"}).status_code == 403
    )
    r = world["cab"].post(f"{API}/changes/{ch['number']}/decide", json={"decision": "approved"})
    assert r.json()["status"] == "awaiting_approval"
    assert world["cab"].post(f"{API}/changes/{ch['number']}/decide", json={"decision": "approved"}).status_code == 409
    r = world["cab2"].post(f"{API}/changes/{ch['number']}/decide", json={"decision": "approved"})
    assert r.json()["status"] == "approved"
    # moving the window after approval sends it back
    later = datetime.now(UTC) + timedelta(days=3)
    r = world["agent"].patch(
        f"{API}/changes/{ch['number']}",
        json={"planned_start": iso(later), "planned_end": iso(later + timedelta(hours=2))},
    )
    body = r.json()
    assert body["status"] == "awaiting_approval" and all(a["decision"] == "pending" for a in body["approvals"])
    assert {a["round"] for a in body["approvals"]} == {2}
    # an edit that isn't material doesn't
    world["cab"].post(f"{API}/changes/{ch['number']}/decide", json={"decision": "approved"})
    world["cab2"].post(f"{API}/changes/{ch['number']}/decide", json={"decision": "approved"})
    r = world["agent"].patch(f"{API}/changes/{ch['number']}", json={"title": "Add ledger index"})
    assert r.json()["status"] == "approved"
    assert world["agent"].post(f"{API}/changes/{ch['number']}/finish", json={"outcome": "completed"}).status_code == 409
    world["agent"].post(f"{API}/changes/{ch['number']}/start")
    r = world["agent"].post(f"{API}/changes/{ch['number']}/finish", json={"outcome": "failed"})
    assert r.status_code == 422
    r = world["agent"].post(
        f"{API}/changes/{ch['number']}/finish", json={"outcome": "completed", "note": "Done in 12 minutes."}
    )
    assert r.json()["status"] == "completed" and r.json()["actual_end"]


def test_rejection_and_emergency(world):
    ch = _change(world, change_type="normal")
    world["agent"].post(f"{API}/changes/{ch['number']}/submit", json={"approver_ids": [world["cab"].user["id"]]})
    r = world["cab"].post(f"{API}/changes/{ch['number']}/decide", json={"decision": "rejected"})
    assert r.status_code == 422  # needs a reason
    r = world["cab"].post(
        f"{API}/changes/{ch['number']}/decide", json={"decision": "rejected", "comment": "Not during close."}
    )
    assert r.json()["status"] == "rejected"
    em = _change(world, change_type="emergency", title="Patch exploited firewall")
    world["agent"].post(
        f"{API}/changes/{em['number']}/submit",
        json={"approver_ids": [world["cab"].user["id"], world["cab2"].user["id"]]},
    )
    r = world["cab2"].post(f"{API}/changes/{em['number']}/decide", json={"decision": "approved"})
    assert r.json()["status"] == "approved"  # one approval is enough for an emergency
    std = _change(world, change_type="standard", title="Monthly patching", backout="")
    r = world["agent"].post(f"{API}/changes/{std['number']}/submit", json={})
    assert r.json()["status"] == "approved"


def test_submit_checks_completeness(world):
    r = world["agent"].post(f"{API}/changes", json={"title": "Something vague"})
    ch = r.json()
    r = world["agent"].post(f"{API}/changes/{ch['number']}/submit", json={"approver_ids": [world["cab"].user["id"]]})
    fields = {e["field"] for e in r.json()["errors"]}
    assert fields == {"planned_start", "plan", "backout", "ci_ids"}


def test_conflicts_and_freezes(world, admin):
    a = _change(world)
    world["agent"].post(f"{API}/changes/{a['number']}/submit", json={"approver_ids": [world["cab"].user["id"]]})
    # touches ERP, which relies on the database server in a's window
    b = _change(world, title="Upgrade ERP", ci_ids=[world["erp"]["id"]])
    # a draft sees what's already planned, so its author can move it before asking anyone
    got = world["agent"].get(f"{API}/changes/{b['number']}/conflicts").json()
    assert [c["ref"] for c in got] == [a["ref"]] and "ERP" in got[0]["detail"]
    start = datetime.fromisoformat(a["planned_start"])
    admin.post(
        f"{API}/freezes",
        json={
            "name": "Month-end close",
            "starts_at": iso(start - timedelta(hours=6)),
            "ends_at": iso(start + timedelta(hours=6)),
        },
    )
    got = world["agent"].get(f"{API}/changes/{a['number']}/conflicts").json()
    assert {c["kind"] for c in got} == {"freeze"}  # b is still a draft
    impact = world["agent"].get(f"{API}/changes/{a['number']}/impact").json()
    assert [s["name"] for s in impact["services"]] == ["ERP", "Payroll"]
    cal = (
        world["agent"]
        .get(
            f"{API}/changes",
            params={
                "state": "scheduled",
                "start": iso(start - timedelta(days=1)),
                "end": iso(start + timedelta(days=1)),
            },
        )
        .json()
    )
    assert cal["total"] == 1  # drafts aren't on the calendar
    world["agent"].post(f"{API}/changes/{b['number']}/submit", json={"approver_ids": [world["cab"].user["id"]]})
    got = world["agent"].get(f"{API}/changes/{a['number']}/conflicts").json()
    assert b["ref"] in [c["ref"] for c in got]
