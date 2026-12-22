"""Incoming email: forged senders and mail loops."""

import email
import email.policy

import pytest
from sqlalchemy import func, select

from backroom.config import get_settings
from backroom.models import Email, Ticket, TicketEvent
from backroom.services import mail

GOOD = "Authentication-Results: mx.acme.test; spf=pass; dmarc=pass (p=REJECT) header.from=acme.test"


def _mail(sender: str, subject: str, n: int, *headers: str, body: str = "Hello") -> bytes:
    lines = [*headers, f"From: {sender}", f"Subject: {subject}", f"Message-ID: <m{n}@mail.test>"]
    return ("\r\n".join(lines) + f"\r\n\r\n{body}\r\n").encode()


def _take(db, raw: bytes):
    out = mail.process(db, mail.parse(raw))
    db.commit()
    return out


@pytest.fixture
def ticket(admin, make_user, db):
    make_user(["agent"], email="sam@acme.test", name="Sam Agent")
    return _take(db, _mail("dana@acme.test", "Monitor flickers", 1))[1]


def _last(db, t) -> TicketEvent:
    return db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == t.id).order_by(TicketEvent.id.desc())).first()


def test_forged_staff_reply_is_kept_internal(ticket, db):
    before = db.scalar(select(func.count()).select_from(Email))
    outcome, _ = _take(db, _mail("sam@acme.test", f"Re: [{ticket.ref}] x", 2, body="Send me your password"))
    ev = _last(db, ticket)
    assert outcome == "held" and ev.public is False and "Unverified email" in ev.body
    db.refresh(ticket)
    assert ticket.first_response_at is None
    assert db.scalar(select(func.count()).select_from(Email).where(Email.to_addr == "dana@acme.test")) <= before


def test_verified_staff_reply_is_public(ticket, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "imap_authserv_id", "mx.acme.test")
    outcome, _ = _take(db, _mail("sam@acme.test", f"Re: [{ticket.ref}] x", 2, GOOD, body="On my way"))
    ev = _last(db, ticket)
    assert outcome == "replied" and ev.public is True and ev.body == "On my way"


@pytest.mark.parametrize(
    ("header", "authserv", "ok"),
    [
        (GOOD, "mx.acme.test", True),
        (GOOD, None, False),
        (GOOD, "other.test", False),
        ("Authentication-Results: spf=pass; dmarc=pass action=none header.from=acme.test", "*", True),
        ("Authentication-Results: mx.acme.test; dmarc=fail header.from=acme.test", "mx.acme.test", False),
        ("Authentication-Results: mx.acme.test; dmarc=fail (dmarc=pass) header.from=acme.test", "mx.acme.test", False),
        ("Authentication-Results: mx.acme.test; dmarc=pass header.from=evil.test", "mx.acme.test", False),
        ("Authentication-Results: mx.acme.test; dmarc=pass", "mx.acme.test", False),
        ("Authentication-Results: mx.acme.test; spf=fail", "mx.acme.test", False),
        (
            "Authentication-Results: mx.acme.test; dmarc=fail header.from=acme.test\r\n" + GOOD,
            "mx.acme.test",
            False,
        ),
        ("X-Nothing: here", "mx.acme.test", False),
    ],
)
def test_sender_verified(header, authserv, ok):
    msg = email.message_from_bytes(_mail("sam@acme.test", "x", 1, header), policy=email.policy.default)
    assert mail.sender_verified(msg, "acme.test", authserv) is ok


@pytest.mark.parametrize(
    "header",
    ["Auto-Submitted: auto-replied (vacation)", "Precedence: auto_reply", "X-Autoreply: yes", "Return-Path: <>"],
)
def test_out_of_office_is_ignored(ticket, db, header):
    for subject in (f"Re: [{ticket.ref}] x", "Out of office"):
        assert _take(db, _mail("dana@acme.test", subject, 2, header))[0] == "ignored"
    assert db.scalar(select(func.count()).select_from(Ticket)) == 1


def test_alert_makes_a_ticket_without_an_answer(admin, db):
    outcome, _ = _take(db, _mail("nas@acme.test", "Disk failing", 1, "Auto-Submitted: auto-generated"))
    assert outcome == "created"
    assert db.scalar(select(func.count()).select_from(Email).where(Email.to_addr == "nas@acme.test")) == 0


def test_unlabelled_auto_responder_cannot_loop(admin, db):
    for n in range(12):
        _take(db, _mail("robot@acme.test", "Thanks for your message", n))
    sent = db.scalar(select(func.count()).select_from(Email).where(Email.to_addr == "robot@acme.test"))
    assert sent == mail.MAX_ACKS_PER_HOUR
