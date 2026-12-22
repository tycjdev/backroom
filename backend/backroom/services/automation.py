"""Routing rules for new tickets, and outbound webhooks.

A rule is a list of conditions and a list of actions. Rules run in `sort` order when a ticket is created,
before its SLA clock is set, so a rule that raises the priority also tightens the targets. Rules fill in what
the person raising the ticket left blank: they never move a ticket that an agent already routed, and they
only ever raise a priority, never lower it.

Webhooks get a signed JSON body for each event they subscribe to. Delivery runs on the job queue, so a slow
or failing receiver never slows the desk, and failures retry with backoff.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from backroom import jobs
from backroom.config import get_settings
from backroom.models import ConfigurationItem, GroupMember, Ticket, User
from backroom.models.automation import Rule, Webhook

log = logging.getLogger("backroom.automation")

FIELDS = {
    "text": "Title or description",
    "title": "Title",
    "channel": "Channel",
    "ticket_type": "Type",
    "priority": "Priority",
    "category_id": "Category",
    "requester_id": "Requester",
    "requester_department_id": "Requester's department",
    "ci_type": "Affected item type",
    "catalogue_item_id": "Catalogue item",
}
TEXT_OPS = ("contains", "not_contains")
VALUE_OPS = ("is", "is_not", "in")
ACTIONS = ("set_group", "set_assignee", "set_category", "set_priority", "notify", "add_note")
PRIORITY_RANK = {"p1": 1, "p2": 2, "p3": 3, "p4": 4}


def _field(db: Session, t: Ticket, field: str) -> Any:
    if field == "text":
        return f"{t.title}\n{t.description}"
    if field == "requester_department_id":
        req = t.requester or db.get(User, t.requester_id)
        return req.department_id if req else None
    if field == "ci_type":
        if t.ci_id is None:
            return None
        ci = db.get(ConfigurationItem, t.ci_id)
        return ci.ci_type if ci else None
    return getattr(t, field)


def _words(value: Any) -> list[str]:
    items = value if isinstance(value, list) else str(value or "").split(",")
    return [w.strip().lower() for w in items if str(w).strip()]


def matches(db: Session, t: Ticket, cond: dict[str, Any]) -> bool:
    got = _field(db, t, cond["field"])
    op, want = cond["op"], cond.get("value")
    if op in TEXT_OPS:
        haystack = str(got or "").lower()
        hit = any(w in haystack for w in _words(want))
        return hit if op == "contains" else not hit
    if op == "in":
        return got in (want or [])
    same = got == want
    return same if op == "is" else not same


def rule_matches(db: Session, t: Ticket, rule: Rule) -> bool:
    if not rule.conditions:
        return True
    results = (matches(db, t, c) for c in rule.conditions)
    return any(results) if rule.match == "any" else all(results)


def _agent_ok(db: Session, user_id: int, group_id: int | None) -> bool:
    u = db.get(User, user_id)
    if u is None or not u.is_active or not u.has_role("admin", "agent"):
        return False
    if group_id is None:
        return True
    return bool(
        db.scalar(select(GroupMember.user_id).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id))
    )


def apply_rules(db: Session, t: Ticket, *, locked: set[str] | None = None) -> list[dict[str, Any]]:
    """Runs active rules against a new ticket. `locked` names fields the creator chose, which rules leave alone.

    Returns what each matching rule did, for the ticket's history."""
    from backroom.services import desk  # avoid a cycle: desk imports nothing from here

    locked = set(locked or ())
    done: list[dict[str, Any]] = []
    rules = db.scalars(
        select(Rule).where(Rule.active.is_(True), Rule.trigger == "ticket_created").order_by(Rule.sort, Rule.id)
    ).all()
    for rule in rules:
        if not rule_matches(db, t, rule):
            continue
        changes: list[str] = []
        for act in rule.actions:
            kind, value = act.get("type"), act.get("value")
            if kind == "set_group" and "group_id" not in locked and value:
                if t.assignee_id and not _agent_ok(db, t.assignee_id, value):
                    t.assignee_id = None
                t.group_id = value
                locked.add("group_id")
                changes.append("group")
            elif kind == "set_assignee" and "assignee_id" not in locked and value:
                if _agent_ok(db, value, t.group_id):
                    t.assignee_id = value
                    locked.add("assignee_id")
                    changes.append("assignee")
            elif kind == "set_category" and "category_id" not in locked and value:
                t.category_id = value
                locked.add("category_id")
                changes.append("category")
            elif kind == "set_priority" and value in PRIORITY_RANK:
                if PRIORITY_RANK[value] < PRIORITY_RANK.get(t.priority, 4):
                    t.priority = value
                    changes.append("priority")
            elif kind == "notify" and value:
                ids = {int(v) for v in (value if isinstance(value, list) else [value])}
                desk.notify(db, ids, "rule", f"{t.ref} matched “{rule.name}”", t.title, desk.link(t))
                changes.append("notified")
            elif kind == "add_note" and value:
                desk.add_event(db, t, "note", None, str(value)[:4000], False, {"rule": rule.id})
                changes.append("note")
        rule.runs += 1
        rule.last_run_at = datetime.now(UTC)
        done.append({"rule": rule.id, "name": rule.name, "changes": changes})
        if rule.stop:
            break
    if t.assignee_id and t.status == "new":
        t.status = "open"
    return done


# ---------------------------------------------------------------- webhooks


def ticket_data(t: Ticket) -> dict[str, Any]:
    base = get_settings().base_url.rstrip("/")
    return {
        "ref": t.ref,
        "number": t.number,
        "title": t.title,
        "type": t.ticket_type,
        "status": t.status,
        "priority": t.priority,
        "group": t.group.name if t.group else None,
        "assignee": t.assignee.name if t.assignee else None,
        "requester": t.requester.name if t.requester else None,
        "url": f"{base}/desk/{t.number}",
    }


def record_data(kind: str, obj: Any) -> dict[str, Any]:
    base = get_settings().base_url.rstrip("/")
    path = "problems" if kind == "problem" else "changes"
    data = {"ref": obj.ref, "number": obj.number, "title": obj.title, "status": obj.status}
    data["url"] = f"{base}/{path}/{obj.number}"
    if kind == "change":
        data["type"] = obj.change_type
        data["risk"] = obj.risk
    return data


def emit(db: Session, event: str, data: dict[str, Any]) -> int:
    """Queues one delivery per active webhook that wants this event. Runs in the caller's transaction, so a
    rolled-back change sends nothing."""
    hooks = db.scalars(select(Webhook).where(Webhook.active.is_(True), Webhook.events.contains([event]))).all()
    stamp = datetime.now(UTC).isoformat()
    for h in hooks:
        jobs.enqueue(db, "webhook", {"webhook_id": h.id, "event": event, "occurred_at": stamp, "data": data})
    return len(hooks)


def chat_text(event: str, data: dict[str, Any]) -> str:
    verb = {
        "ticket.created": "New",
        "ticket.assigned": "Assigned",
        "ticket.resolved": "Resolved",
        "ticket.sla_breached": "SLA missed on",
        "problem.created": "New problem",
        "problem.resolved": "Problem resolved:",
        "change.submitted": "Change awaiting approval:",
        "change.approved": "Change approved:",
        "change.rejected": "Change rejected:",
        "change.completed": "Change completed:",
        "change.failed": "Change failed:",
    }.get(event, event)
    if event == "ping":
        return "Test message from Backroom. This webhook is working."
    who = f" ({data['assignee']})" if event == "ticket.assigned" and data.get("assignee") else ""
    return f"{verb} {data.get('ref', '')}: {data.get('title', '')}{who}\n{data.get('url', '')}".strip()


def body_for(h: Webhook, event: str, occurred_at: str, data: dict[str, Any]) -> bytes:
    if h.format == "chat":
        payload: dict[str, Any] = {"text": chat_text(event, data)}
    else:
        payload = {"event": event, "occurred_at": occurred_at, "data": data}
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()


def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={mac}"


def deliver(db: Session, h: Webhook, event: str, occurred_at: str, data: dict[str, Any]) -> tuple[bool, str]:
    body = body_for(h, event, occurred_at, data)
    ts = str(int(datetime.now(UTC).timestamp()))
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Backroom-Webhooks/1",
        "Backroom-Event": event,
        "Backroom-Signature": sign(h.secret, ts, body),
    }
    ok, note, status = False, "", None
    try:
        r = httpx.post(h.url, content=body, headers=headers, timeout=10, follow_redirects=False)
        status = r.status_code
        ok = 200 <= r.status_code < 300
        note = "" if ok else f"HTTP {r.status_code}: {r.text[:200]}"
    except httpx.HTTPError as exc:
        note = f"{type(exc).__name__}: {exc}"[:300]
    h.last_status = status
    h.last_error = None if ok else note
    h.last_sent_at = datetime.now(UTC)
    h.deliveries += 1
    if not ok:
        h.failures += 1
    return ok, note


def run_delivery(db: Session, payload: dict[str, Any]) -> None:
    h = db.get(Webhook, payload["webhook_id"])
    if h is None or not h.active:
        return
    ok, note = deliver(db, h, payload["event"], payload["occurred_at"], payload["data"])
    db.commit()  # keep the delivery record even when the job is about to retry
    if not ok:
        raise RuntimeError(note)
