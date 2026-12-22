from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from backroom.models import Ticket

API = "/api/v1"


def _raise(client, **kw):
    r = client.post(f"{API}/tickets", json={"title": "Laptop slow", "description": "", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_desk_report(admin, make_user, db):
    agent = make_user(["agent"], "sam@acme.test", "Sam Santos")
    emp = make_user(["employee"], "bea@acme.test", "Bea Cruz")
    g = admin.post(f"{API}/groups", json={"name": "Service desk", "member_ids": [agent.user["id"]]}).json()
    a = _raise(agent, group_id=g["id"], impact=1, urgency=1)  # p1
    b = _raise(emp)
    c = _raise(emp)
    r = agent.patch(
        f"{API}/tickets/{a['number']}",
        json={"assignee_id": agent.user["id"], "status": "resolved", "resolution_code": "fixed"},
    )
    assert r.status_code == 200, r.text
    # c missed its target and is eight days old
    old = datetime.now(UTC) - timedelta(days=8)
    db.execute(update(Ticket).where(Ticket.number == c["number"]).values(created_at=old, resolve_breached=True))
    db.commit()

    rep = agent.get(f"{API}/reports/desk").json()
    assert rep["range"]["days"] == 30 and len(rep["daily"]) == 30
    assert rep["totals"]["created"] == 3 and rep["totals"]["resolved"] == 1
    assert rep["totals"]["open_now"] == 2 and rep["totals"]["breached_open"] == 1
    assert sum(d["created"] for d in rep["daily"]) == 3
    p1 = next(p for p in rep["sla"]["by_priority"] if p["priority"] == "p1")
    assert p1["resolved"] == 1 and p1["met"] == 1 and p1["pct"] == 100.0
    assert rep["sla"]["resolve"]["pct"] == 100.0
    nogroup = next(x for x in rep["backlog"] if x["group"] == "No group")
    assert nogroup["total"] == 2 and nogroup["older_than_week"] == 1 and nogroup["breached"] == 1
    assert {x["bucket"]: x["count"] for x in rep["ageing"]}["1 to 4 weeks"] == 1
    assert rep["agents"][0]["name"] == "Sam Santos" and rep["agents"][0]["resolved"] == 1
    assert {x["channel"] for x in rep["channels"]} == {"agent", "portal"}
    assert b["number"]  # still open

    # range rules and access
    assert agent.get(f"{API}/reports/desk?start=2026-05-01&end=2026-04-01").status_code == 422
    assert emp.get(f"{API}/reports/desk").status_code == 403
