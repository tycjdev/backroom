import hashlib
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from sqlalchemy import select

from backroom import jobs, tasks  # noqa: F401  (registers the webhook handler)
from backroom.models import Job, Ticket, TicketEvent

API = "/api/v1"


@pytest.fixture
def team(admin, make_user):
    net = make_user(["agent"], "nina@acme.test", "Nina Ramos")
    desk_agent = make_user(["agent"], "sam@acme.test", "Sam Santos")
    emp = make_user(["employee"], "bea@acme.test", "Bea Cruz")
    network = admin.post(f"{API}/groups", json={"name": "Network", "member_ids": [net.user["id"]]}).json()
    service = admin.post(f"{API}/groups", json={"name": "Service desk", "member_ids": [desk_agent.user["id"]]}).json()
    return {"net": net, "desk": desk_agent, "emp": emp, "network": network, "service": service}


def _rule(admin, **kw):
    body = {"name": "Wi-Fi to Network", "conditions": [], "actions": [], **kw}
    r = admin.post(f"{API}/rules", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _raise(client, **kw):
    r = client.post(f"{API}/tickets", json={"title": "Wi-Fi keeps dropping", "description": "Floor 12", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_rule_routes_and_raises_priority(admin, team, db):
    _rule(
        admin,
        conditions=[{"field": "text", "op": "contains", "value": "wifi, wi-fi, vpn"}],
        actions=[
            {"type": "set_group", "value": team["network"]["id"]},
            {"type": "set_assignee", "value": team["net"].user["id"]},
            {"type": "set_priority", "value": "p2"},
            {"type": "add_note", "value": "Check the floor's access point first."},
        ],
    )
    t = _raise(team["emp"])
    assert t["group"]["name"] == "Network"
    assert t["assignee"]["id"] == team["net"].user["id"] and t["status"] == "open"
    assert t["priority"] == "p2"
    # the SLA clock follows the raised priority
    p2 = next(p for p in admin.get(f"{API}/sla-policies").json() if p["priority"] == "p2")
    assert db.scalar(select(Ticket.sla_policy_id).where(Ticket.number == t["number"])) == p2["id"]
    events = team["net"].get(f"{API}/tickets/{t['number']}/events").json()
    assert any(e["kind"] == "note" and "access point" in e["body"] for e in events)
    assert any(e["kind"] == "system" and e["data"].get("rules") for e in events)
    # the requester never sees the rule's internal note
    mine = team["emp"].get(f"{API}/tickets/{t['number']}/events").json()
    assert not any(e["kind"] == "note" for e in mine)
    assert admin.get(f"{API}/rules").json()[0]["runs"] == 1
    # an unrelated ticket is left alone
    other = _raise(team["emp"], title="Printer jam", description="Tray 2")
    assert other["group"] is None and other["priority"] == "p4"


def test_rules_never_override_an_agent_or_lower_priority(admin, team):
    _rule(
        admin,
        actions=[{"type": "set_group", "value": team["network"]["id"]}, {"type": "set_priority", "value": "p3"}],
    )
    t = _raise(team["desk"], group_id=team["service"]["id"], impact=1, urgency=1)
    assert t["group"]["name"] == "Service desk" and t["priority"] == "p1"


def test_rule_order_any_match_and_stop(admin, team):
    first = _rule(
        admin,
        name="VIP",
        match="any",
        conditions=[
            {"field": "requester_id", "op": "is", "value": team["emp"].user["id"]},
            {"field": "title", "op": "contains", "value": "ceo"},
        ],
        actions=[{"type": "set_group", "value": team["service"]["id"]}],
        stop=True,
    )
    second = _rule(admin, name="Everything else", actions=[{"type": "set_group", "value": team["network"]["id"]}])
    assert _raise(team["emp"])["group"]["name"] == "Service desk"
    # reorder: the catch-all now runs first and wins
    r = admin.put(f"{API}/rules-order", json={"ids": [second["id"], first["id"]]})
    assert r.status_code == 200 and [x["id"] for x in r.json()] == [second["id"], first["id"]]
    assert _raise(team["emp"])["group"]["name"] == "Network"
    r = admin.put(f"{API}/rules-order", json={"ids": [second["id"]]})
    assert r.status_code == 422


def test_rule_validation_and_dry_run(admin, team):
    r = admin.post(
        f"{API}/rules",
        json={
            "name": "bad",
            "conditions": [{"field": "priority", "op": "contains", "value": "p1"}],
            "actions": [{"type": "set_priority", "value": "p2"}],
        },
    )
    assert r.status_code == 422
    r = admin.post(f"{API}/rules", json={"name": "bad", "actions": [{"type": "set_group", "value": 9999}]})
    assert r.status_code == 422 and r.json()["code"] == "bad_reference"
    r = admin.post(
        f"{API}/rules", json={"name": "bad", "actions": [{"type": "set_assignee", "value": team["emp"].user["id"]}]}
    )
    assert r.status_code == 422
    t = _raise(team["emp"])
    rule = _rule(
        admin,
        conditions=[
            {"field": "channel", "op": "is", "value": "portal"},
            {"field": "title", "op": "contains", "value": "vpn"},
        ],
        actions=[{"type": "set_priority", "value": "p1"}],
    )
    r = admin.post(f"{API}/rules/{rule['id']}/try", json={"ticket_number": t["number"]}).json()
    assert r == {"matched": False, "conditions": [True, False]}
    # only admins manage rules
    assert team["desk"].get(f"{API}/rules").status_code == 403


class _Receiver(BaseHTTPRequestHandler):
    got: list = []
    status = 200

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _Receiver.got.append((dict(self.headers), body))
        self.send_response(_Receiver.status)
        self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture
def receiver():
    _Receiver.got, _Receiver.status = [], 200
    srv = HTTPServer(("127.0.0.1", 0), _Receiver)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_port}/hook", _Receiver
    srv.shutdown()


def test_webhook_signed_delivery(admin, team, receiver, db):
    url, rx = receiver
    r = admin.post(f"{API}/webhooks", json={"name": "Ops", "url": url, "events": ["ticket.created", "ticket.resolved"]})
    assert r.status_code == 201, r.text
    hook = r.json()
    secret = hook["secret"]
    assert secret.startswith("whsec_") and "secret" not in admin.get(f"{API}/webhooks").json()[0]
    t = _raise(team["emp"])
    assert jobs.drain(db) >= 1
    headers, body = rx.got[-1]
    payload = json.loads(body)
    assert payload["event"] == "ticket.created" and payload["data"]["ref"] == f"INC-{t['number']}"
    stamp, mac = (part.split("=", 1)[1] for part in headers["Backroom-Signature"].split(","))
    want = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    assert hmac.compare_digest(mac, want)
    # an event the hook didn't ask for sends nothing
    before = len(rx.got)
    team["desk"].patch(f"{API}/tickets/{t['number']}", json={"assignee_id": team["desk"].user["id"]})
    jobs.drain(db)
    assert len(rx.got) == before
    listed = admin.get(f"{API}/webhooks").json()[0]
    assert listed["deliveries"] == 1 and listed["last_status"] == 200


def test_webhook_failure_retries_and_records(admin, team, receiver, db):
    url, rx = receiver
    rx.status = 500
    admin.post(f"{API}/webhooks", json={"name": "Chat", "url": url, "format": "chat", "events": ["ticket.created"]})
    _raise(team["emp"])
    jobs.drain(db)
    job = db.scalar(select(Job).where(Job.kind == "webhook"))
    assert job.status == "queued" and job.attempts == 1 and "HTTP 500" in job.last_error
    listed = admin.get(f"{API}/webhooks").json()[0]
    assert listed["failures"] == 1 and listed["last_status"] == 500
    assert json.loads(rx.got[-1][1])["text"].startswith("New INC-")


def test_webhook_test_ping_and_url_rules(admin, receiver):
    url, rx = receiver
    for bad in ("ftp://x.test/hook", "http://user:pw@x.test/hook", "http://169.254.169.254/latest", "hook"):
        r = admin.post(f"{API}/webhooks", json={"name": "x", "url": bad, "events": ["ticket.created"]})
        assert r.status_code == 422, bad
    r = admin.post(f"{API}/webhooks", json={"name": "x", "url": url, "events": ["nope"]})
    assert r.status_code == 422
    hook = admin.post(f"{API}/webhooks", json={"name": "x", "url": url, "events": ["ticket.created"]}).json()
    r = admin.post(f"{API}/webhooks/{hook['id']}/test").json()
    assert r == {"ok": True, "status": 200, "error": None}
    assert json.loads(rx.got[-1][1])["event"] == "ping"
    new = admin.post(f"{API}/webhooks/{hook['id']}/secret").json()
    assert new["secret"] != hook["secret"]


def test_change_and_resolve_events_are_emitted(admin, team, receiver, db):
    url, rx = receiver
    admin.post(f"{API}/webhooks", json={"name": "all", "url": url, "events": ["ticket.resolved"]})
    t = _raise(team["emp"])
    r = team["desk"].patch(
        f"{API}/tickets/{t['number']}", json={"status": "resolved", "resolution_code": "fixed", "resolution_note": "ok"}
    )
    assert r.status_code == 200, r.text
    jobs.drain(db)
    assert [json.loads(b)["event"] for _, b in rx.got] == ["ticket.resolved"]


def test_email_ticket_runs_rules(admin, team, db):
    from backroom.services import mail

    _rule(
        admin,
        conditions=[{"field": "channel", "op": "is", "value": "email"}],
        actions=[{"type": "set_group", "value": team["service"]["id"]}],
    )
    raw = (
        b"From: Bea Cruz <bea@acme.test>\r\nTo: it@acme.test\r\nSubject: Monitor flickers\r\n"
        b"Message-ID: <m1@acme.test>\r\n\r\nIt flickers.\r\n"
    )
    what, t = mail.process(db, mail.parse(raw))
    db.commit()
    assert what == "created" and t.group_id == team["service"]["id"]
    assert db.scalar(
        select(TicketEvent).where(
            TicketEvent.ticket_id == t.id, TicketEvent.kind == "system", TicketEvent.data["rules"].is_not(None)
        )
    )
