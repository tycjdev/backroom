"""Routing rules and webhooks. Admin only."""

from __future__ import annotations

import ipaddress
import secrets
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from backroom.api.common import Schema
from backroom.auth import DB, Principal, require
from backroom.errors import Problem, not_found
from backroom.models import Category, Group, Ticket, User
from backroom.models.automation import WEBHOOK_EVENTS, Rule, Webhook
from backroom.services import audit, automation

router = APIRouter(tags=["automation"])
Admin = Annotated[Principal, Depends(require())]

Op = Literal["contains", "not_contains", "is", "is_not", "in"]
Field_ = Literal[
    "text",
    "title",
    "channel",
    "ticket_type",
    "priority",
    "category_id",
    "requester_id",
    "requester_department_id",
    "ci_type",
    "catalogue_item_id",
]
ActionType = Literal["set_group", "set_assignee", "set_category", "set_priority", "notify", "add_note"]


class Condition(BaseModel):
    field: Field_
    op: Op
    value: str | int | list[str] | list[int] | None = None

    @model_validator(mode="after")
    def _shape(self) -> Condition:
        if self.op in automation.TEXT_OPS:
            if self.field not in ("text", "title"):
                raise ValueError("Use “contains” only with the title or description.")
            if not automation._words(self.value):
                raise ValueError("Give at least one word to look for.")
        elif self.field in ("text", "title"):
            raise ValueError("Text fields take “contains” or “doesn't contain”.")
        elif self.op == "in" and not isinstance(self.value, list):
            raise ValueError("“is one of” needs a list.")
        return self


class Action(BaseModel):
    type: ActionType
    value: str | int | list[int] | None = None

    @model_validator(mode="after")
    def _shape(self) -> Action:
        if self.value in (None, "", []):
            raise ValueError("Every action needs a value.")
        if self.type == "set_priority" and self.value not in automation.PRIORITY_RANK:
            raise ValueError("Priority is p1 to p4.")
        return self


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    active: bool = True
    match: Literal["all", "any"] = "all"
    conditions: list[Condition] = Field(default_factory=list, max_length=20)
    actions: list[Action] = Field(min_length=1, max_length=10)
    stop: bool = False


class RuleOut(Schema):
    id: int
    name: str
    trigger: str
    active: bool
    match: str
    conditions: list[dict[str, Any]]
    actions: list[dict[str, Any]]
    sort: int
    stop: bool
    runs: int
    last_run_at: datetime | None


def _check_refs(db: Session, body: RuleIn) -> None:
    errors = []
    for i, a in enumerate(body.actions):
        ok = True
        if a.type == "set_group":
            ok = db.get(Group, a.value) is not None
        elif a.type == "set_category":
            ok = db.get(Category, a.value) is not None
        elif a.type == "set_assignee":
            u = db.get(User, a.value)
            ok = u is not None and u.is_active and u.has_role("admin", "agent")
        elif a.type == "notify":
            ids = a.value if isinstance(a.value, list) else [a.value]
            ok = all((u := db.get(User, i_)) is not None and u.is_active for i_ in ids)
        if not ok:
            errors.append({"field": f"actions.{i}.value", "message": "Doesn't exist or can't take tickets"})
    if errors:
        raise Problem(
            422, "One of the actions points at something that doesn't exist.", code="bad_reference", errors=errors
        )


def _get_rule(db: Session, rule_id: int) -> Rule:
    r = db.get(Rule, rule_id)
    if r is None:
        raise not_found("rule")
    return r


@router.get("/rules", response_model=list[RuleOut])
def list_rules(db: DB, _: Admin) -> list[Rule]:
    return list(db.scalars(select(Rule).order_by(Rule.sort, Rule.id)))


@router.post("/rules", response_model=RuleOut, status_code=201)
def create_rule(body: RuleIn, db: DB, p: Admin) -> Rule:
    _check_refs(db, body)
    last = db.scalar(select(Rule.sort).order_by(Rule.sort.desc()).limit(1)) or 0
    r = Rule(**body.model_dump(), sort=last + 10)
    db.add(r)
    db.flush()
    audit.record(db, p, "create", "rule", r.id, f"Added rule “{r.name}”")
    db.commit()
    db.refresh(r)
    return r


@router.put("/rules/{rule_id}", response_model=RuleOut)
def update_rule(rule_id: int, body: RuleIn, db: DB, p: Admin) -> Rule:
    r = _get_rule(db, rule_id)
    _check_refs(db, body)
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    audit.record(db, p, "update", "rule", r.id, f"Changed rule “{r.name}”")
    db.commit()
    db.refresh(r)
    return r


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(rule_id: int, db: DB, p: Admin) -> None:
    r = _get_rule(db, rule_id)
    audit.record(db, p, "delete", "rule", r.id, f"Removed rule “{r.name}”")
    db.delete(r)
    db.commit()


class OrderIn(BaseModel):
    ids: list[int] = Field(min_length=1)


@router.put("/rules-order", response_model=list[RuleOut])
def reorder_rules(body: OrderIn, db: DB, p: Admin) -> list[Rule]:
    rules = {r.id: r for r in db.scalars(select(Rule))}
    if set(body.ids) != set(rules) or len(body.ids) != len(rules):
        raise Problem(422, "Send every rule once, in the new order.", code="bad_order")
    for i, rid in enumerate(body.ids):
        rules[rid].sort = (i + 1) * 10
    audit.record(db, p, "update", "rule", None, "Reordered rules")
    db.commit()
    return sorted(rules.values(), key=lambda r: r.sort)


class TryIn(BaseModel):
    ticket_number: int


class TryOut(BaseModel):
    matched: bool
    conditions: list[bool]


@router.post("/rules/{rule_id}/try", response_model=TryOut)
def try_rule(rule_id: int, body: TryIn, db: DB, _: Admin) -> TryOut:
    """Says whether a rule would match an existing ticket. Changes nothing."""
    r = _get_rule(db, rule_id)
    t = db.scalar(select(Ticket).where(Ticket.number == body.ticket_number))
    if t is None:
        raise not_found("ticket")
    return TryOut(
        matched=automation.rule_matches(db, t, r), conditions=[automation.matches(db, t, c) for c in r.conditions]
    )


# ---------------------------------------------------------------- webhooks


def _check_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Use a full http:// or https:// address.")
    if parts.username or parts.password:
        raise ValueError("Put credentials in the receiver, not the address.")
    try:
        ip = ipaddress.ip_address(parts.hostname)
    except ValueError:
        ip = None
    if ip is not None and (ip.is_link_local or ip.is_multicast or ip.is_unspecified):
        raise ValueError("That address can't receive webhooks.")
    return url.strip()


class WebhookIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(max_length=500)
    format: Literal["json", "chat"] = "json"
    events: list[str] = Field(min_length=1)
    active: bool = True

    _url = field_validator("url")(classmethod(lambda cls, v: _check_url(v)))

    @field_validator("events")
    @classmethod
    def _events(cls, v: list[str]) -> list[str]:
        bad = [e for e in v if e not in WEBHOOK_EVENTS]
        if bad:
            raise ValueError(f"Unknown event: {', '.join(bad)}")
        return sorted(set(v), key=WEBHOOK_EVENTS.index)


class WebhookOut(Schema):
    id: int
    name: str
    url: str
    format: str
    events: list[str]
    active: bool
    secret_hint: str
    last_status: int | None
    last_error: str | None
    last_sent_at: datetime | None
    deliveries: int
    failures: int


class WebhookCreated(WebhookOut):
    secret: str


def _out(h: Webhook, *, with_secret: bool = False) -> dict[str, Any]:
    data = {c: getattr(h, c) for c in WebhookOut.model_fields if c != "secret_hint"}
    data["secret_hint"] = f"…{h.secret[-4:]}"
    if with_secret:
        data["secret"] = h.secret
    return data


def _get_hook(db: Session, hook_id: int) -> Webhook:
    h = db.get(Webhook, hook_id)
    if h is None:
        raise not_found("webhook")
    return h


@router.get("/webhooks/events", response_model=list[str])
def webhook_events(_: Admin) -> list[str]:
    return list(WEBHOOK_EVENTS)


@router.get("/webhooks", response_model=list[WebhookOut])
def list_webhooks(db: DB, _: Admin) -> list[dict]:
    return [_out(h) for h in db.scalars(select(Webhook).order_by(Webhook.name))]


@router.post("/webhooks", response_model=WebhookCreated, status_code=201)
def create_webhook(body: WebhookIn, db: DB, p: Admin) -> dict:
    h = Webhook(**body.model_dump(), secret="whsec_" + secrets.token_urlsafe(30))
    db.add(h)
    db.flush()
    audit.record(db, p, "create", "webhook", h.id, f"Added webhook “{h.name}”")
    db.commit()
    db.refresh(h)
    return _out(h, with_secret=True)


@router.put("/webhooks/{hook_id}", response_model=WebhookOut)
def update_webhook(hook_id: int, body: WebhookIn, db: DB, p: Admin) -> dict:
    h = _get_hook(db, hook_id)
    for k, v in body.model_dump().items():
        setattr(h, k, v)
    audit.record(db, p, "update", "webhook", h.id, f"Changed webhook “{h.name}”")
    db.commit()
    db.refresh(h)
    return _out(h)


@router.post("/webhooks/{hook_id}/secret", response_model=WebhookCreated)
def rotate_secret(hook_id: int, db: DB, p: Admin) -> dict:
    h = _get_hook(db, hook_id)
    h.secret = "whsec_" + secrets.token_urlsafe(30)
    audit.record(db, p, "update", "webhook", h.id, f"New signing secret for “{h.name}”")
    db.commit()
    db.refresh(h)
    return _out(h, with_secret=True)


@router.delete("/webhooks/{hook_id}", status_code=204)
def delete_webhook(hook_id: int, db: DB, p: Admin) -> None:
    h = _get_hook(db, hook_id)
    audit.record(db, p, "delete", "webhook", h.id, f"Removed webhook “{h.name}”")
    db.delete(h)
    db.commit()


class PingOut(BaseModel):
    ok: bool
    status: int | None
    error: str | None


@router.post("/webhooks/{hook_id}/test", response_model=PingOut)
def test_webhook(hook_id: int, db: DB, _: Admin) -> PingOut:
    """Sends a `ping` event now and reports what the receiver said."""
    h = _get_hook(db, hook_id)
    ok, note = automation.deliver(
        db, h, "ping", datetime.now(UTC).isoformat(), {"webhook": h.name, "message": "Test from Backroom"}
    )
    db.commit()
    return PingOut(ok=ok, status=h.last_status, error=None if ok else note)
