"""Rules that route new tickets, and webhooks that tell other systems what happened."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backroom.db import Base, Timestamped

RULE_TRIGGERS = ("ticket_created",)
WEBHOOK_EVENTS = (
    "ticket.created",
    "ticket.assigned",
    "ticket.resolved",
    "ticket.sla_breached",
    "problem.created",
    "problem.resolved",
    "change.submitted",
    "change.approved",
    "change.rejected",
    "change.completed",
    "change.failed",
)


class Rule(Timestamped, Base):
    __tablename__ = "automation_rules"
    __table_args__ = (CheckConstraint("trigger in ('ticket_created')", name="trigger_valid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    trigger: Mapped[str] = mapped_column(String(30), default="ticket_created", server_default="ticket_created")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    match: Mapped[str] = mapped_column(String(3), default="all", server_default="all")  # all or any
    conditions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    actions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    sort: Mapped[int] = mapped_column(Integer, default=100, server_default="100")
    stop: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    runs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Webhook(Timestamped, Base):
    __tablename__ = "webhooks"
    __table_args__ = (CheckConstraint("format in ('json','chat')", name="format_valid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str] = mapped_column(String(80))
    format: Mapped[str] = mapped_column(String(10), default="json", server_default="json")
    events: Mapped[list[str]] = mapped_column(ARRAY(String(40)), default=list, server_default="{}")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    last_status: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deliveries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
