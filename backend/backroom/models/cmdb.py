"""CMDB: configuration items (devices, servers, apps, services), their links, assignments and licences."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backroom.db import Base, Timestamped
from backroom.models.core import Department, User

HARDWARE_TYPES = (
    "laptop",
    "desktop",
    "server",
    "virtual_machine",
    "network",
    "printer",
    "phone",
    "monitor",
    "peripheral",
)
SERVICE_TYPES = ("application", "business_service", "database")
CI_TYPES = HARDWARE_TYPES + SERVICE_TYPES
CI_STATUSES = ("planned", "in_stock", "in_use", "in_repair", "retired", "disposed")
CRITICALITY = ("low", "medium", "high", "critical")
REL_KINDS = ("depends_on", "runs_on", "connects_to")
LOCATION_KINDS = ("office", "datacentre", "warehouse", "plant", "remote")
LICENCE_TYPES = ("per_user", "per_device", "site")
BILLING = ("one_time", "monthly", "annual")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} in ({', '.join(repr(v) for v in values)})"


class Location(Timestamped, Base):
    __tablename__ = "locations"
    __table_args__ = (CheckConstraint(_in("kind", LOCATION_KINDS), name="kind_valid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="office", server_default="office")
    address: Mapped[str | None] = mapped_column(String(300))


class Vendor(Timestamped, Base):
    __tablename__ = "vendors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    website: Mapped[str | None] = mapped_column(String(300))
    contact_name: Mapped[str | None] = mapped_column(String(120))
    contact_email: Mapped[str | None] = mapped_column(String(254))
    contact_phone: Mapped[str | None] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)


class Model(Timestamped, Base):
    """A hardware model, e.g. Lenovo ThinkPad T14 Gen 5."""

    __tablename__ = "models"
    __table_args__ = (
        UniqueConstraint("manufacturer", "name", name="uq_models_manufacturer_name"),
        CheckConstraint(_in("ci_type", HARDWARE_TYPES), name="type_valid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    manufacturer: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(120))
    ci_type: Mapped[str] = mapped_column(String(30))
    refresh_months: Mapped[int] = mapped_column(Integer, default=48, server_default="48")
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))


class ConfigurationItem(Timestamped, Base):
    __tablename__ = "configuration_items"
    __table_args__ = (
        CheckConstraint(_in("ci_type", CI_TYPES), name="type_valid"),
        CheckConstraint(_in("status", CI_STATUSES), name="status_valid"),
        CheckConstraint(f"criticality is null or {_in('criticality', CRITICALITY)}", name="criticality_valid"),
        CheckConstraint("purchase_cost is null or purchase_cost >= 0", name="cost_positive"),
        Index("uq_ci_tag", func.lower(text("tag")), unique=True, postgresql_where=text("tag is not null")),
        Index("uq_ci_serial", func.lower(text("serial")), unique=True, postgresql_where=text("serial is not null")),
        Index("ix_ci_warranty_end", "warranty_end", postgresql_where=text("warranty_end is not null")),
        Index("ix_ci_refresh_due", "refresh_due", postgresql_where=text("refresh_due is not null")),
        Index("ix_ci_type_status", "ci_type", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ci_type: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(20), default="in_stock", server_default="in_stock")
    tag: Mapped[str | None] = mapped_column(String(40))
    serial: Mapped[str | None] = mapped_column(String(80))
    hostname: Mapped[str | None] = mapped_column(String(120))
    model_id: Mapped[int | None] = mapped_column(ForeignKey("models.id", ondelete="SET NULL"))
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))
    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("vendors.id", ondelete="SET NULL"))
    purchase_date: Mapped[date | None] = mapped_column(Date)
    purchase_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    warranty_end: Mapped[date | None] = mapped_column(Date)
    refresh_due: Mapped[date | None] = mapped_column(Date)
    criticality: Mapped[str | None] = mapped_column(String(10))
    description: Mapped[str | None] = mapped_column(Text)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    # Facts the agent reports: OS, CPU, memory, disks, network, last user. Never edited by hand.
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    model: Mapped[Model | None] = relationship(lazy="joined")
    location: Mapped[Location | None] = relationship(lazy="joined")
    owner: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[owner_id])
    department: Mapped[Department | None] = relationship(lazy="joined")
    vendor: Mapped[Vendor | None] = relationship(lazy="joined")

    @property
    def is_hardware(self) -> bool:
        return self.ci_type in HARDWARE_TYPES


class Relationship(Base):
    """source --kind--> target, e.g. Payroll app runs_on SRV-APP-02."""

    __tablename__ = "ci_relationships"
    __table_args__ = (
        UniqueConstraint("source_id", "target_id", "kind", name="uq_rel"),
        CheckConstraint("source_id <> target_id", name="not_self"),
        CheckConstraint(_in("kind", REL_KINDS), name="kind_valid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("configuration_items.id", ondelete="CASCADE"), index=True)
    target_id: Mapped[int] = mapped_column(ForeignKey("configuration_items.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (
        Index("uq_assignment_open", "ci_id", unique=True, postgresql_where=text("returned_at is null")),
        CheckConstraint("user_id is not null or location_id is not null", name="has_holder"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ci_id: Mapped[int] = mapped_column(ForeignKey("configuration_items.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))
    checked_out_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    checked_out_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expected_return: Mapped[date | None] = mapped_column(Date)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    returned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)
    return_note: Mapped[str | None] = mapped_column(Text)

    user: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[user_id])
    location: Mapped[Location | None] = relationship(lazy="joined")
    by_user: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[checked_out_by])


class Product(Timestamped, Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("publisher", "name", name="uq_products_publisher_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    publisher: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(160))
    # Lower-case text that identifies this product in installed-software lists from the agent.
    match_pattern: Mapped[str | None] = mapped_column(String(160))


class Licence(Timestamped, Base):
    __tablename__ = "licences"
    __table_args__ = (
        CheckConstraint(_in("licence_type", LICENCE_TYPES), name="type_valid"),
        CheckConstraint(_in("billing", BILLING), name="billing_valid"),
        CheckConstraint("seats_total is null or seats_total >= 0", name="seats_positive"),
        CheckConstraint("cost >= 0", name="cost_positive"),
        CheckConstraint("licence_type = 'site' or seats_total is not null", name="seats_required"),
        Index("ix_licences_renewal", "renewal_date", postgresql_where=text("renewal_date is not null")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), index=True)
    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("vendors.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(160))
    licence_type: Mapped[str] = mapped_column(String(20))
    billing: Mapped[str] = mapped_column(String(20))
    seats_total: Mapped[int | None] = mapped_column(Integer)
    cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0, server_default="0")
    start_date: Mapped[date | None] = mapped_column(Date)
    renewal_date: Mapped[date | None] = mapped_column(Date)
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id", ondelete="SET NULL"))
    notes: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    product: Mapped[Product] = relationship(lazy="joined")
    vendor: Mapped[Vendor | None] = relationship(lazy="joined")
    owner: Mapped[User | None] = relationship(lazy="joined")
    department: Mapped[Department | None] = relationship(lazy="joined")


class LicenceSeat(Base):
    __tablename__ = "licence_seats"
    __table_args__ = (
        CheckConstraint("(user_id is null) <> (ci_id is null)", name="one_holder"),
        Index(
            "uq_seat_user",
            "licence_id",
            "user_id",
            unique=True,
            postgresql_where=text("released_at is null and user_id is not null"),
        ),
        Index(
            "uq_seat_ci",
            "licence_id",
            "ci_id",
            unique=True,
            postgresql_where=text("released_at is null and ci_id is not null"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    licence_id: Mapped[int] = mapped_column(ForeignKey("licences.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    ci_id: Mapped[int | None] = mapped_column(ForeignKey("configuration_items.id", ondelete="CASCADE"), index=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[user_id])
    ci: Mapped[ConfigurationItem | None] = relationship(lazy="joined")


ALERT_KINDS = ("warranty", "renewal", "refresh", "over_allocated")


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint(_in("kind", ALERT_KINDS), name="kind_valid"),
        CheckConstraint("status in ('open','snoozed','done')", name="status_valid"),
        CheckConstraint("(ci_id is null) <> (licence_id is null)", name="one_subject"),
        Index(
            "uq_alert_open",
            "kind",
            "ci_id",
            "licence_id",
            unique=True,
            postgresql_where=text("status <> 'done'"),
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    ci_id: Mapped[int | None] = mapped_column(ForeignKey("configuration_items.id", ondelete="CASCADE"))
    licence_id: Mapped[int | None] = mapped_column(ForeignKey("licences.id", ondelete="CASCADE"))
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="open", server_default="open")
    snoozed_until: Mapped[date | None] = mapped_column(Date)
    message: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    closed_reason: Mapped[str | None] = mapped_column(String(20))  # manual, resolved

    ci: Mapped[ConfigurationItem | None] = relationship(lazy="joined")
    licence: Mapped[Licence | None] = relationship(lazy="joined")
