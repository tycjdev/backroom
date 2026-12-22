"""Problems, changes, their approvals, change freezes and a shared activity log."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backroom.db import Base, Timestamped
from backroom.models.cmdb import ConfigurationItem
from backroom.models.core import Group, User

PROBLEM_STATUSES = ("new", "investigating", "known_error", "resolved", "closed")
PROBLEM_OPEN = ("new", "investigating", "known_error")
CHANGE_TYPES = ("standard", "normal", "emergency")
CHANGE_STATUSES = (
    "draft",
    "awaiting_approval",
    "approved",
    "rejected",
    "in_progress",
    "completed",
    "failed",
    "cancelled",
)
CHANGE_ACTIVE = ("draft", "awaiting_approval", "approved", "in_progress")
RISKS = ("low", "medium", "high")
DECISIONS = ("pending", "approved", "rejected")

problem_number = Sequence("problem_number_seq", start=101)
change_number = Sequence("change_number_seq", start=201)


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} in ({', '.join(repr(v) for v in values)})"


class Problem(Timestamped, Base):
    """The cause behind one or more incidents."""

    __tablename__ = "problems"
    __table_args__ = (
        CheckConstraint(_in("status", PROBLEM_STATUSES), name="status_valid"),
        CheckConstraint("priority in ('p1','p2','p3','p4')", name="priority_valid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[int] = mapped_column(
        BigInteger, problem_number, server_default=problem_number.next_value(), unique=True
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(String(20), default="new", server_default="new")
    priority: Mapped[str] = mapped_column(String(2), default="p3", server_default="p3")
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id", ondelete="SET NULL"))
    ci_id: Mapped[int | None] = mapped_column(ForeignKey("configuration_items.id", ondelete="SET NULL"), index=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    root_cause: Mapped[str | None] = mapped_column(Text)
    workaround: Mapped[str | None] = mapped_column(Text)
    fix: Mapped[str | None] = mapped_column(Text)
    kb_article_id: Mapped[int | None] = mapped_column(ForeignKey("kb_articles.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    assignee: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[assignee_id])
    group: Mapped[Group | None] = relationship(lazy="joined")
    ci: Mapped[ConfigurationItem | None] = relationship(lazy="joined")

    @property
    def ref(self) -> str:
        return f"PRB-{self.number}"


class Change(Timestamped, Base):
    __tablename__ = "changes"
    __table_args__ = (
        CheckConstraint(_in("status", CHANGE_STATUSES), name="status_valid"),
        CheckConstraint(_in("change_type", CHANGE_TYPES), name="type_valid"),
        CheckConstraint(_in("risk", RISKS), name="risk_valid"),
        CheckConstraint(
            "planned_end is null or planned_start is null or planned_end > planned_start", name="window_order"
        ),
        Index("ix_changes_window", "planned_start", "planned_end"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[int] = mapped_column(
        BigInteger, change_number, server_default=change_number.next_value(), unique=True
    )
    title: Mapped[str] = mapped_column(String(200))
    change_type: Mapped[str] = mapped_column(String(10), default="normal", server_default="normal")
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    risk: Mapped[str] = mapped_column(String(10), default="medium", server_default="medium")
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    plan: Mapped[str] = mapped_column(Text, default="", server_default="")
    backout: Mapped[str] = mapped_column(Text, default="", server_default="")
    test_plan: Mapped[str] = mapped_column(Text, default="", server_default="")
    planned_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    actual_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    actual_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id", ondelete="SET NULL"))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    problem_id: Mapped[int | None] = mapped_column(ForeignKey("problems.id", ondelete="SET NULL"), index=True)
    outcome_note: Mapped[str | None] = mapped_column(Text)

    assignee: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[assignee_id])
    created_by: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[created_by_id])
    group: Mapped[Group | None] = relationship(lazy="joined")
    problem: Mapped[Problem | None] = relationship(lazy="joined")

    @property
    def ref(self) -> str:
        return f"CHG-{self.number}"


class ChangeItem(Base):
    """A configuration item the change touches."""

    __tablename__ = "change_items"

    change_id: Mapped[int] = mapped_column(ForeignKey("changes.id", ondelete="CASCADE"), primary_key=True)
    ci_id: Mapped[int] = mapped_column(
        ForeignKey("configuration_items.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class ChangeApproval(Base):
    __tablename__ = "change_approvals"
    __table_args__ = (
        UniqueConstraint("change_id", "approver_id", "round", name="uq_change_approver_round"),
        CheckConstraint(_in("decision", DECISIONS), name="decision_valid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    change_id: Mapped[int] = mapped_column(ForeignKey("changes.id", ondelete="CASCADE"), index=True)
    approver_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    round: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    decision: Mapped[str] = mapped_column(String(10), default="pending", server_default="pending")
    comment: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    approver: Mapped[User] = relationship(lazy="joined")


class Freeze(Timestamped, Base):
    """A window when normal changes shouldn't happen, e.g. month-end close."""

    __tablename__ = "change_freezes"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="order"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(String(300))


class Activity(Base):
    """Notes and state changes on problems and changes."""

    __tablename__ = "activities"
    __table_args__ = (
        CheckConstraint("entity in ('problem','change')", name="entity_valid"),
        Index("ix_activities_entity", "entity", "entity_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    entity: Mapped[str] = mapped_column(String(10))
    entity_id: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    author: Mapped[User | None] = relationship(lazy="joined")
