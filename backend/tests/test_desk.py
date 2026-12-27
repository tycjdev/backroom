from datetime import timedelta

import pytest
from sqlalchemy import select, update

from backroom.models import Email, Job, Notification, Ticket
from backroom.services import desk, mail

API = "/api/v1"


@pytest.fixture
def team(admin, make_user):
    agent = make_user(["agent"], "sam@acme.test", "Sam Santos")
    other = make_user(["agent"], "olu@acme.test", "Olu Reyes")
    emp = make_user(["employee"], "bea@acme.test", "Bea Cruz")
    emp2 = make_user(["employee"], "carl@acme.test", "Carl Lim")
    g = admin.post(f"{API}/groups", json={"name": "Service desk", "member_ids": [agent.user["id"]]}).json()
    return {"agent": agent, "other": other, "emp": emp, "emp2": emp2, "group": g}


def _raise(client, **kw):
    body = {"title": "Laptop won't charge", "description": "The light stays off.", **kw}
    r = client.post(f"{API}/tickets", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_setup_installs_sla_defaults(admin):
    pols = admin.get(f"{API}/sla-policies").json()
    assert len(pols) == 8
    p1 = next(p for p in pols if p["ticket_type"] == "incident" and p["priority"] == "p1")
    assert p1["response_minutes"] == 15
    cal = admin.get(f"{API}/calendar").json()
    assert cal["hours"]["mon"] == [["08:00", "17:00"]]
    assert cal["hours"]["sun"] == []


def test_employee_ticket_is_scoped_to_them(team):
    t = _raise(team["emp"], impact=1, urgency=1, assignee_id=team["agent"].user["id"])
    # employees can't route or assign; priority still comes from impact and urgency
    assert t["assignee"] is None and t["status"] == "new"
    assert t["priority"] == "p1" and t["channel"] == "portal"
    assert t["ref"].startswith("INC-") and t["number"] >= 1001
    assert t["resolve_due_at"] is not None
    assert team["emp2"].get(f"{API}/tickets/{t['number']}").status_code == 404
    assert team["emp"].get(f"{API}/tickets").status_code == 403
    mine = team["emp"].get(f"{API}/me/tickets").json()
    assert [x["number"] for x in mine["items"]] == [t["number"]]


def test_priority_matrix():
    assert desk.priority_for(1, 1) == "p1"
    assert desk.priority_for(1, 2) == "p2"
    assert desk.priority_for(2, 2) == "p3"
    assert desk.priority_for(1, 3) == "p3"
    assert desk.priority_for(3, 3) == "p4"


def test_assign_reply_and_first_response(team, db):
    t = _raise(team["emp"])
    agent = team["agent"]
    r = agent.patch(
        f"{API}/tickets/{t['number']}", json={"group_id": team["group"]["id"], "assignee_id": agent.user["id"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "open"
    bad = agent.patch(f"{API}/tickets/{t['number']}", json={"assignee_id": team["other"].user["id"]})
    assert bad.status_code == 422 and bad.json()["code"] == "not_in_group"
    note = agent.post(f"{API}/tickets/{t['number']}/events", json={"body": "Probably the adapter.", "public": False})
    assert note.status_code == 201
    assert agent.get(f"{API}/tickets/{t['number']}").json()["first_response_at"] is None
    reply = agent.post(f"{API}/tickets/{t['number']}/events", json={"body": "Can you try another socket?"})
    assert reply.status_code == 201
    got = agent.get(f"{API}/tickets/{t['number']}").json()
    assert got["first_response_at"] is not None
    # the requester sees replies but not internal notes
    kinds = [(e["kind"], e["body"]) for e in team["emp"].get(f"{API}/tickets/{t['number']}/events").json()]
    assert ("reply", "Can you try another socket?") in kinds
    assert all(b != "Probably the adapter." for _, b in kinds)
    assert (
        team["emp"].post(f"{API}/tickets/{t['number']}/events", json={"body": "x", "public": False}).status_code == 403
    )
    # the requester heard about it by email and in the app
    assert db.scalar(select(Email).where(Email.subject.like("%Update on%"))) is not None
    assert db.scalar(
        select(Notification).where(Notification.user_id == team["emp"].user["id"], Notification.kind == "reply")
    )
    assert db.scalar(select(Job).where(Job.kind == "send-email")) is not None


def test_waiting_pauses_the_clock_and_reply_reopens(team, db):
    t = _raise(team["emp"])
    agent = team["agent"]
    agent.patch(f"{API}/tickets/{t['number']}", json={"status": "waiting_on_requester"})
    got = agent.get(f"{API}/tickets/{t['number']}").json()
    assert got["sla_paused_at"] is not None
    # pretend we waited a week: two days can be a weekend, when the clock rightly stands still
    db.execute(update(Ticket).where(Ticket.number == t["number"]).values(sla_paused_at=desk.now() - timedelta(days=7)))
    db.commit()
    before = got["resolve_due_at"]
    team["emp"].post(f"{API}/tickets/{t['number']}/events", json={"body": "Tried it, still dead."})
    got = agent.get(f"{API}/tickets/{t['number']}").json()
    assert got["status"] == "open" and got["sla_paused_at"] is None
    assert got["resolve_due_at"] > before


def test_resolve_needs_a_code_and_reopens_on_reply(team):
    t = _raise(team["emp"])
    agent = team["agent"]
    r = agent.patch(f"{API}/tickets/{t['number']}", json={"status": "resolved"})
    assert r.status_code == 422 and r.json()["code"] == "resolution_required"
    r = agent.patch(
        f"{API}/tickets/{t['number']}",
        json={"status": "resolved", "resolution_code": "fixed", "resolution_note": "Replaced the charger."},
    )
    assert r.status_code == 200 and r.json()["resolved_at"] is not None
    team["emp"].post(f"{API}/tickets/{t['number']}/events", json={"body": "It died again."})
    got = agent.get(f"{API}/tickets/{t['number']}").json()
    assert got["status"] == "open" and got["resolved_at"] is None and got["resolution_code"] is None
    agent.patch(f"{API}/tickets/{t['number']}", json={"status": "closed"})
    r = team["emp"].post(f"{API}/tickets/{t['number']}/events", json={"body": "Hello?"})
    assert r.status_code == 409


def test_queue_views_and_counts(team):
    agent = team["agent"]
    a = _raise(team["emp"], title="Printer jam")
    b = _raise(agent, title="VPN drops", group_id=team["group"]["id"], impact=1, urgency=1)
    agent.patch(f"{API}/tickets/{a['number']}", json={"assignee_id": agent.user["id"]})
    mine = agent.get(f"{API}/tickets", params={"view": "mine"}).json()
    assert [x["number"] for x in mine["items"]] == [a["number"]]
    unassigned = agent.get(f"{API}/tickets", params={"view": "unassigned"}).json()
    assert [x["number"] for x in unassigned["items"]] == [b["number"]]
    found = agent.get(f"{API}/tickets", params={"view": "all", "q": b["ref"]}).json()
    assert found["total"] == 1
    counts = agent.get(f"{API}/tickets/counts").json()
    assert counts["mine"] == 1 and counts["open"] == 2
    # p1 sorts first in the default view
    assert agent.get(f"{API}/tickets").json()["items"][0]["number"] == b["number"]


def test_merge(team):
    a = _raise(team["emp"], title="Wi-Fi down on 5F")
    b = _raise(team["emp2"], title="No internet 5th floor")
    r = team["agent"].post(f"{API}/tickets/{b['number']}/merge", json={"into": a["number"]})
    assert r.status_code == 200
    src = team["agent"].get(f"{API}/tickets/{b['number']}").json()
    assert src["status"] == "closed" and src["resolution_code"] == "duplicate" and src["merged_into_id"] == a["id"]


def test_catalogue_request_validates_form(admin, team):
    item = admin.post(
        f"{API}/catalogue",
        json={
            "name": "New starter laptop",
            "group_id": team["group"]["id"],
            "priority": "p3",
            "form": [
                {"key": "start_date", "label": "Start date", "type": "date", "required": True},
                {"key": "os", "label": "Operating system", "type": "select", "options": ["Windows", "macOS"]},
                {"key": "monitor", "label": "Extra monitor", "type": "checkbox"},
            ],
        },
    )
    assert item.status_code == 201, item.text
    iid = item.json()["id"]
    r = team["emp"].post(f"{API}/catalogue/{iid}/request", json={"answers": {"os": "Linux"}})
    assert r.status_code == 422
    fields = {e["field"] for e in r.json()["errors"]}
    assert fields == {"answers.start_date", "answers.os"}
    r = team["emp"].post(
        f"{API}/catalogue/{iid}/request", json={"answers": {"start_date": "2027-01-04", "os": "macOS", "monitor": True}}
    )
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["ref"].startswith("REQ-") and t["priority"] == "p3" and t["group"]["id"] == team["group"]["id"]
    assert "Operating system: macOS" in t["description"] and "Extra monitor: Yes" in t["description"]
    bad = admin.post(f"{API}/catalogue", json={"name": "Bad", "form": [{"key": "x", "label": "X", "type": "select"}]})
    assert bad.status_code == 422


def test_attachments(team):
    t = _raise(team["emp"])
    r = team["emp"].post(
        f"{API}/tickets/{t['number']}/attachments", files={"file": ("photo.png", b"\x89PNG fake", "image/png")}
    )
    assert r.status_code == 201, r.text
    att = r.json()
    got = team["agent"].get(f"{API}/attachments/{att['id']}")
    assert got.status_code == 200 and got.content == b"\x89PNG fake"
    assert team["emp2"].get(f"{API}/attachments/{att['id']}").status_code == 404
    html = team["emp"].post(
        f"{API}/tickets/{t['number']}/attachments", files={"file": ("x.html", b"<script>", "text/html")}
    )
    got = team["emp"].get(f"{API}/attachments/{html.json()['id']}")
    assert got.headers["content-type"] == "application/octet-stream"
    assert got.headers["content-disposition"].startswith("attachment")


def test_sla_watch_flags_breach(team, db):
    t = _raise(team["emp"], impact=1, urgency=1)
    db.execute(
        update(Ticket).where(Ticket.number == t["number"]).values(resolve_due_at=desk.now() - timedelta(minutes=1))
    )
    db.commit()
    assert desk.sla_watch(db)["breached"] >= 1
    db.commit()
    got = team["agent"].get(f"{API}/tickets/{t['number']}").json()
    assert got["resolve_breached"] is True
    assert team["agent"].get(f"{API}/tickets/counts").json()["breaching"] == 1


def test_inbound_email_creates_then_threads(team, db):
    raw = (
        b"From: Dana Uy <dana@acme.test>\r\nTo: it@acme.test\r\nSubject: Monitor flickers\r\n"
        b"Message-ID: <m1@mail.test>\r\n\r\nMy second screen keeps flickering.\r\n"
    )
    outcome, t = mail.process(db, mail.parse(raw))
    db.commit()
    assert outcome == "created" and t.channel == "email" and t.requester.email == "dana@acme.test"
    assert mail.process(db, mail.parse(raw))[0] == "duplicate"
    reply = (
        f"From: dana@acme.test\r\nSubject: Re: [{t.ref}] We've got it\r\nMessage-ID: <m2@mail.test>\r\n\r\n"
        "Still happening.\r\n\r\nOn Mon, IT wrote:\r\n> earlier text\r\n"
    ).encode()
    outcome, same = mail.process(db, mail.parse(reply))
    db.commit()
    assert outcome == "replied" and same.id == t.id
    events = team["agent"].get(f"{API}/tickets/{t.number}/events").json()
    assert any(e["body"] == "Still happening." for e in events)


def test_kb_search_and_visibility(admin, team):
    agent = team["agent"]
    pub = agent.post(
        f"{API}/kb",
        json={
            "title": "Reset your VPN token",
            "body": "Open the **Authenticator** app and tap reset.",
            "status": "published",
        },
    ).json()
    agent.post(
        f"{API}/kb",
        json={"title": "VPN server rebuild notes", "body": "Internal only.", "internal": True, "status": "published"},
    )
    agent.post(f"{API}/kb", json={"title": "VPN draft", "body": "Not ready.", "status": "draft"})
    emp_hits = team["emp"].get(f"{API}/kb", params={"q": "vpn"}).json()
    assert [a["id"] for a in emp_hits["items"]] == [pub["id"]]
    assert emp_hits["items"][0]["excerpt"].startswith("Open the Authenticator")
    assert agent.get(f"{API}/kb", params={"q": "vpn"}).json()["total"] == 3
    sug = team["emp"].get(f"{API}/kb/suggest", params={"q": "my vpn token expired"}).json()
    assert [a["id"] for a in sug] == [pub["id"]]
    r = agent.put(
        f"{API}/kb/{pub['id']}", json={"title": "Reset your VPN token", "body": "New steps.", "status": "published"}
    )
    assert r.json()["version"] == 2
    assert len(agent.get(f"{API}/kb/{pub['id']}/versions").json()) == 2
    assert team["emp"].post(f"{API}/kb", json={"title": "Mine", "body": ""}).status_code == 403
    team["emp"].post(f"{API}/kb/{pub['id']}/feedback", json={"helpful": True})
    assert agent.get(f"{API}/kb/{pub['id']}").json()["helpful"] == 1


def test_notifications(team):
    agent = team["agent"]
    _raise(team["emp"], group_id=None)
    n = agent.get(f"{API}/notifications/unread-count").json()["count"]
    assert n >= 1
    agent.post(f"{API}/notifications/read", json={})
    assert agent.get(f"{API}/notifications/unread-count").json()["count"] == 0


def test_business_hours_admin(admin):
    hours = {"mon": [["09:00", "18:00"]], "tue": [["09:00", "18:00"]]}
    r = admin.put(f"{API}/calendar", json={"hours": hours})
    assert r.status_code == 200 and r.json()["hours"]["wed"] == []
    assert admin.put(f"{API}/calendar", json={"hours": {"mon": [["18:00", "09:00"]]}}).status_code == 422
    h = admin.post(f"{API}/calendar/holidays", json={"day": "2026-12-30", "name": "Rizal Day"})
    assert h.status_code == 201
    assert admin.post(f"{API}/calendar/holidays", json={"day": "2026-12-30", "name": "Again"}).status_code == 409


def test_suggestions_split_hyphenated_words(admin):
    admin.post("/api/v1/kb", json={"title": "Month-end close is slow", "body": "Run it early.", "status": "published"})
    r = admin.get("/api/v1/kb/suggest", params={"q": "the month-end thing"})
    assert [a["title"] for a in r.json()] == ["Month-end close is slow"]
