"""Ticket rules: priority, SLA clocks, status changes, timeline events, notifications and email."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backroom.config import get_settings
from backroom.errors import Problem
from backroom.jobs import enqueue
from backroom.models import (
    BusinessCalendar,
    Email,
    GroupMember,
    Holiday,
    Notification,
    SlaPolicy,
    Ticket,
    TicketEvent,
    User,
)
from backroom.models.desk import OPEN_STATUSES, PAUSED_STATUSES
from backroom.services.sla import DEFAULT_HOURS, Calendar, add_minutes, minutes_between

DEFAULT_TARGETS = {
    # (type, priority): (response minutes, resolve minutes, business hours?)
    ("incident", "p1"): (15, 240, False),
    ("incident", "p2"): (30, 480, True),
    ("incident", "p3"): (240, 1440, True),
    ("incident", "p4"): (480, 2400, True),
    ("request", "p1"): (60, 480, True),
    ("request", "p2"): (240, 960, True),
    ("request", "p3"): (480, 2400, True),
    ("request", "p4"): (480, 4800, True),
}

STATUS_LABEL = {
    "new": "New",
    "open": "Open",
    "waiting_on_requester": "Waiting on requester",
    "waiting_on_vendor": "Waiting on vendor",
    "resolved": "Resolved",
    "closed": "Closed",
}


def now() -> datetime:
    return datetime.now(UTC)


def priority_for(impact: int, urgency: int) -> str:
    """ITIL impact x urgency matrix: 1 is high, 3 is low."""
    score = impact + urgency
    return {2: "p1", 3: "p2", 4: "p3"}.get(score, "p4")


def install_defaults(db: Session, tz: str) -> None:
    """Business hours and SLA targets for a new install. Called from setup."""
    if db.scalar(select(BusinessCalendar.id).limit(1)) is None:
        cal = BusinessCalendar(name="Office hours", timezone=tz, hours=DEFAULT_HOURS)
        db.add(cal)
        db.flush()
    else:
        cal = db.scalars(select(BusinessCalendar).order_by(BusinessCalendar.id)).first()
    if db.scalar(select(SlaPolicy.id).limit(1)) is None:
        for (ttype, pr), (resp, res, business) in DEFAULT_TARGETS.items():
            db.add(
                SlaPolicy(
                    ticket_type=ttype,
                    priority=pr,
                    response_minutes=resp,
                    resolve_minutes=res,
                    calendar_id=cal.id if business else None,
                )
            )
    db.flush()


def calendar_for(db: Session, calendar_id: int | None) -> Calendar | None:
    if calendar_id is None:
        return None
    cal = db.get(BusinessCalendar, calendar_id)
    if cal is None:
        return None
    days = set(db.scalars(select(Holiday.day).where(Holiday.calendar_id == cal.id)))
    return Calendar(cal.timezone, cal.hours, days)


def apply_sla(db: Session, t: Ticket) -> None:
    """Sets due times from the matching policy, counting time paused while waiting on the requester."""
    policy = db.scalars(
        select(SlaPolicy).where(SlaPolicy.ticket_type == t.ticket_type, SlaPolicy.priority == t.priority)
    ).first()
    t.sla_policy_id = policy.id if policy else None
    if policy is None:
        t.response_due_at = t.resolve_due_at = None
        return
    cal = calendar_for(db, policy.calendar_id)
    start = t.created_at or now()
    t.response_due_at = add_minutes(start, policy.response_minutes, cal)
    t.resolve_due_at = add_minutes(start, policy.resolve_minutes + (t.sla_paused_minutes or 0), cal)


def _policy_calendar(db: Session, t: Ticket) -> Calendar | None:
    policy = db.get(SlaPolicy, t.sla_policy_id) if t.sla_policy_id else None
    return calendar_for(db, policy.calendar_id) if policy else None


def add_event(
    db: Session,
    t: Ticket,
    kind: str,
    author_id: int | None,
    body: str | None = None,
    public: bool = True,
    data: dict | None = None,
) -> TicketEvent:
    ev = TicketEvent(ticket_id=t.id, kind=kind, author_id=author_id, body=body, public=public, data=data or {})
    db.add(ev)
    t.updated_at = now()
    return ev


def set_status(
    db: Session,
    t: Ticket,
    status: str,
    actor_id: int | None,
    resolution_code: str | None = None,
    resolution_note: str | None = None,
) -> None:
    if status == t.status:
        return
    old = t.status
    if status == "resolved" and not resolution_code:
        raise Problem(
            422,
            "Choose how it was resolved.",
            code="resolution_required",
            errors=[{"field": "resolution_code", "message": "Required to resolve"}],
        )
    if old == "closed":
        raise Problem(409, "Closed tickets can't change. Raise a new one and link it.", code="closed")
    moment = now()
    cal = _policy_calendar(db, t)
    # pause / resume the resolve clock
    if old in PAUSED_STATUSES and t.sla_paused_at is not None:
        t.sla_paused_minutes += minutes_between(t.sla_paused_at, moment, cal)
        t.sla_paused_at = None
        if t.sla_policy_id:
            policy = db.get(SlaPolicy, t.sla_policy_id)
            if policy is not None:
                t.resolve_due_at = add_minutes(t.created_at, policy.resolve_minutes + t.sla_paused_minutes, cal)
    if status in PAUSED_STATUSES:
        t.sla_paused_at = moment
    if status == "resolved":
        t.resolved_at = moment
        t.resolution_code = resolution_code
        t.resolution_note = resolution_note
        if t.resolve_due_at and moment > t.resolve_due_at:
            t.resolve_breached = True
    elif status == "closed":
        t.closed_at = moment
        if t.resolved_at is None:
            t.resolved_at = moment
            t.resolution_code = resolution_code or t.resolution_code or "cancelled"
    elif old in ("resolved",):
        t.resolved_at = None
        t.resolution_code = None
        t.resolution_note = None
    t.status = status
    add_event(
        db,
        t,
        "status",
        actor_id,
        resolution_note if status == "resolved" else None,
        True,
        {"from": old, "to": status, "resolution_code": resolution_code},
    )
    if status == "resolved":
        from backroom.services import automation

        automation.emit(db, "ticket.resolved", automation.ticket_data(t))


def mark_first_response(t: Ticket, actor: User) -> None:
    if t.first_response_at is None and actor.id != t.requester_id and actor.has_role("admin", "agent"):
        t.first_response_at = now()
        if t.response_due_at and t.first_response_at > t.response_due_at:
            t.response_breached = True


def notify(
    db: Session,
    user_ids: set[int] | list[int],
    kind: str,
    title: str,
    body: str | None = None,
    link: str | None = None,
    skip: int | None = None,
) -> None:
    for uid in set(user_ids):
        if uid and uid != skip:
            db.add(Notification(user_id=uid, kind=kind, title=title[:200], body=(body or "")[:500] or None, link=link))


def watchers(db: Session, t: Ticket) -> set[int]:
    """Who on the IT side should hear about a ticket: its assignee, else its group, else every agent."""
    if t.assignee_id:
        return {t.assignee_id}
    if t.group_id:
        return set(db.scalars(select(GroupMember.user_id).where(GroupMember.group_id == t.group_id)))
    return set(db.scalars(select(User.id).where(User.is_active.is_(True), User.roles.contains(["agent"]))))


def link(t: Ticket) -> str:
    return f"/desk/{t.number}"


def queue_email(db: Session, to: str, subject: str, body: str, t: Ticket | None = None) -> Email:
    domain = get_settings().base_url.split("//")[-1].split("/")[0].split(":")[0] or "backroom.local"
    msg_id = f"<{uuid.uuid4().hex}@{domain}>"
    if t is not None and t.email_message_id is None:
        t.email_message_id = msg_id
    em = Email(
        to_addr=to,
        subject=subject,
        body=body,
        message_id=msg_id,
        in_reply_to=t.email_message_id if t is not None and t.email_message_id != msg_id else None,
        ticket_id=t.id if t is not None else None,
    )
    db.add(em)
    db.flush()
    enqueue(db, "send-email", {"email_id": em.id})
    return em


def email_requester(db: Session, t: Ticket, headline: str, body: str) -> None:
    requester = db.get(User, t.requester_id)
    if requester is None or not requester.email:
        return
    base = get_settings().base_url.rstrip("/")
    text = (
        f"{body}\n\n"
        f"View or reply: {base}/portal/tickets/{t.number}\n"
        f"You can also reply to this email. Please keep [{t.ref}] in the subject.\n"
    )
    queue_email(db, requester.email, f"[{t.ref}] {headline}", text, t)


def sla_watch(db: Session, warn_minutes: int = 60) -> dict[str, int]:
    """Flags breaches and sends one warning before the resolve deadline.

    Uses plain UPDATEs that keep updated_at, so a ticket's "last updated" still means the last thing a person did.
    """
    moment = now()
    warned = breached = 0
    tickets = db.scalars(
        select(Ticket).where(
            Ticket.status.in_(OPEN_STATUSES), Ticket.status.not_in(PAUSED_STATUSES), Ticket.resolve_due_at.is_not(None)
        )
    ).unique()
    changes: list[tuple[int, dict]] = []
    for t in tickets:
        assert t.resolve_due_at is not None
        values: dict = {}
        if t.first_response_at is None and t.response_due_at and moment > t.response_due_at and not t.response_breached:
            values["response_breached"] = True
            notify(db, watchers(db, t), "sla_breach", f"{t.ref} missed its response target", t.title, link(t))
            breached += 1
        if moment > t.resolve_due_at and not t.resolve_breached:
            values["resolve_breached"] = True
            notify(db, watchers(db, t), "sla_breach", f"{t.ref} is past its resolve target", t.title, link(t))
            from backroom.services import automation

            automation.emit(db, "ticket.sla_breached", automation.ticket_data(t))
            breached += 1
        elif (
            not t.resolve_breached
            and t.warned_at is None
            and t.resolve_due_at - moment <= timedelta(minutes=warn_minutes)
        ):
            values["warned_at"] = moment
            notify(db, watchers(db, t), "sla_warning", f"{t.ref} is due within the hour", t.title, link(t))
            warned += 1
        if values:
            changes.append((t.id, values))
    for tid, values in changes:
        db.execute(update(Ticket).where(Ticket.id == tid).values(**values, updated_at=Ticket.updated_at))
    db.flush()
    return {"warned": warned, "breached": breached}
