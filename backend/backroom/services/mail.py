"""Outgoing mail through SMTP and incoming mail from an IMAP mailbox."""

from __future__ import annotations

import contextlib
import email
import email.policy
import imaplib
import logging
import re
import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backroom.config import get_settings
from backroom.models import Email, Ticket, TicketEvent, User

log = logging.getLogger("backroom.mail")
REF_RE = re.compile(r"\[(INC|REQ)-(\d+)\]", re.I)


def send(db: Session, email_id: int) -> str:
    em = db.get(Email, email_id)
    if em is None or em.status != "queued":
        return "skipped"
    s = get_settings()
    if not s.smtp_host:
        em.status, em.sent_at = "logged", datetime.now(UTC)
        log.info("email logged (no SMTP host)", extra={"to": em.to_addr, "subject": em.subject})
        return "logged"
    msg = EmailMessage()
    msg["From"] = formataddr(("IT Service Desk", s.smtp_from))
    msg["To"] = em.to_addr
    msg["Subject"] = em.subject
    msg["Message-ID"] = em.message_id
    if em.in_reply_to:
        msg["In-Reply-To"] = em.in_reply_to
        msg["References"] = em.in_reply_to
    msg.set_content(em.body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            if s.smtp_starttls:
                smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password or "")
            smtp.send_message(msg)
    except Exception as exc:
        em.error = str(exc)[:2000]
        raise
    em.status, em.sent_at, em.error = "sent", datetime.now(UTC), None
    return "sent"


_QUOTE_START = re.compile(r"^(On .{5,200} wrote:|-----Original Message-----|From: .+)$", re.M)


def strip_quoted(text: str) -> str:
    """Keeps only the new part of a reply."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    m = _QUOTE_START.search(text)
    if m:
        text = text[: m.start()]
    lines = [ln for ln in text.splitlines() if not ln.startswith(">")]
    return "\n".join(lines).strip()


def parse(raw: bytes) -> dict:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    name, addr = parseaddr(str(msg.get("From", "")))
    body = ""
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is not None:
        body = part.get_content()
        if part.get_content_type() == "text/html":
            body = re.sub(r"<br\s*/?>|</p>", "\n", body, flags=re.I)
            body = re.sub(r"<[^>]+>", "", body)
    refs = " ".join(str(msg.get(h, "")) for h in ("In-Reply-To", "References"))
    return {
        "from_addr": addr.lower(),
        "from_name": name or addr.split("@")[0],
        "subject": str(msg.get("Subject", "")).strip() or "(no subject)",
        "body": strip_quoted(body or ""),
        "message_id": str(msg.get("Message-ID", "")).strip() or None,
        "references": re.findall(r"<[^>]+>", refs),
    }


def find_ticket(db: Session, parsed: dict) -> Ticket | None:
    m = REF_RE.search(parsed["subject"])
    if m:
        t = db.scalars(select(Ticket).where(Ticket.number == int(m.group(2)))).first()
        if t is not None:
            return t
    if parsed["references"]:
        tid = db.scalar(select(Email.ticket_id).where(Email.message_id.in_(parsed["references"])))
        if tid:
            return db.get(Ticket, tid)
        return db.scalars(select(Ticket).where(Ticket.email_message_id.in_(parsed["references"]))).first()
    return None


def process(db: Session, parsed: dict) -> tuple[str, Ticket | None]:
    """Turns one parsed email into a reply on its ticket, or a new incident."""
    from backroom.services import automation, desk

    addr = parsed["from_addr"]
    if not addr or "@" not in addr:
        return "ignored", None
    s = get_settings()
    if addr == (s.smtp_from or "").lower() or addr == (s.imap_user or "").lower():
        return "ignored", None  # our own mail
    if parsed["message_id"] and (
        db.scalar(select(Ticket.id).where(Ticket.email_message_id == parsed["message_id"]))
        or db.scalar(select(TicketEvent.id).where(TicketEvent.email_message_id == parsed["message_id"]))
    ):
        return "duplicate", None
    sender = db.scalars(select(User).where(func.lower(User.email) == addr)).first()
    t = find_ticket(db, parsed)
    if t is not None and sender is not None and (sender.id == t.requester_id or sender.has_role("admin", "agent")):
        if t.status == "closed":
            t = None  # a closed ticket starts a fresh one
        else:
            is_requester = sender.id == t.requester_id
            ev = desk.add_event(db, t, "reply", sender.id, parsed["body"] or "(empty email)", True, {"via": "email"})
            ev.email_message_id = parsed["message_id"]
            if is_requester and t.status in ("waiting_on_requester", "resolved"):
                desk.set_status(db, t, "open", sender.id)
            if is_requester:
                desk.notify(
                    db,
                    desk.watchers(db, t),
                    "reply",
                    f"{t.ref}: {sender.name} replied",
                    parsed["body"][:200],
                    desk.link(t),
                )
            else:
                desk.mark_first_response(t, sender)
            return "replied", t
    if sender is None:
        sender = User(email=addr, name=parsed["from_name"][:120], roles=["employee"])
        db.add(sender)
        db.flush()
    t = Ticket(
        ticket_type="incident",
        title=parsed["subject"][:200],
        description=parsed["body"],
        channel="email",
        requester_id=sender.id,
        created_by_id=sender.id,
        impact=3,
        urgency=3,
        priority="p4",
        email_message_id=parsed["message_id"],
    )
    db.add(t)
    db.flush()
    db.refresh(t)
    ran = automation.apply_rules(db, t)
    db.flush()
    db.refresh(t)
    desk.apply_sla(db, t)
    desk.add_event(db, t, "system", sender.id, None, True, {"created": True, "via": "email"})
    if ran:
        desk.add_event(db, t, "system", None, None, False, {"rules": ran})
    desk.notify(db, desk.watchers(db, t), "new_ticket", f"New {t.ref} by email: {t.title}", None, desk.link(t))
    desk.email_requester(
        db,
        t,
        f"We've got it: {t.title}",
        f"Hi {sender.name.split(' ')[0]},\n\nYour request is logged as {t.ref}. "
        "We'll reply here when someone picks it up.",
    )
    automation.emit(db, "ticket.created", automation.ticket_data(t))
    return "created", t


def poll(db: Session, limit: int = 50) -> int:
    s = get_settings()
    if not s.imap_host:
        return 0
    handled = 0
    box = imaplib.IMAP4_SSL(s.imap_host, s.imap_port, timeout=30)
    try:
        box.login(s.imap_user or "", s.imap_password or "")
        box.select(s.imap_folder)
        _, data = box.search(None, "UNSEEN")
        for num in (data[0].split() if data and data[0] else [])[:limit]:
            _, parts = box.fetch(num, "(RFC822)")
            raw = parts[0][1] if parts and isinstance(parts[0], tuple) else None
            if raw:
                try:
                    process(db, parse(raw))
                    db.commit()
                except Exception:
                    db.rollback()
                    log.exception("could not process an incoming email")
            box.store(num, "+FLAGS", "\\Seen")
            handled += 1
    finally:
        with contextlib.suppress(Exception):
            box.logout()
    return handled
