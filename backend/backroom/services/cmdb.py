"""CMDB rules shared by the API, imports and the agent."""

import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backroom.errors import Problem
from backroom.models import ConfigurationItem, Department, Licence, LicenceSeat, Location, Model, User, Vendor


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def default_refresh_due(ci: ConfigurationItem) -> date | None:
    if ci.purchase_date and ci.model is not None:
        return add_months(ci.purchase_date, ci.model.refresh_months)
    return None


def annual_cost(lic: Licence) -> Decimal:
    if lic.cancelled_at is not None:
        return Decimal(0)
    if lic.billing == "monthly":
        return (lic.cost or Decimal(0)) * 12
    if lic.billing == "annual":
        return lic.cost or Decimal(0)
    return Decimal(0)  # one-time purchases count in the year they were bought


def seats_used(db: Session, licence_id: int) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(LicenceSeat)
            .where(LicenceSeat.licence_id == licence_id, LicenceSeat.released_at.is_(None))
        )
        or 0
    )


_REFS = {
    "model_id": (Model, "model"),
    "location_id": (Location, "location"),
    "owner_id": (User, "person"),
    "department_id": (Department, "department"),
    "vendor_id": (Vendor, "vendor"),
}


def check_refs(db: Session, data: dict) -> None:
    for field, (cls, label) in _REFS.items():
        value = data.get(field)
        if value is not None and db.get(cls, value) is None:
            raise Problem(
                422,
                f"That {label} doesn't exist.",
                code="bad_reference",
                errors=[{"field": field, "message": f"Unknown {label}"}],
            )


def unique_tag_serial(db: Session, tag: str | None, serial: str | None, except_id: int | None = None) -> None:
    for field, value in (("tag", tag), ("serial", serial)):
        if not value:
            continue
        col = getattr(ConfigurationItem, field)
        stmt = select(ConfigurationItem.id).where(func.lower(col) == value.lower())
        if except_id:
            stmt = stmt.where(ConfigurationItem.id != except_id)
        if db.scalar(stmt):
            label = "asset tag" if field == "tag" else "serial number"
            raise Problem(
                409,
                f"Another item already has that {label}.",
                code=f"{field}_taken",
                errors=[{"field": field, "message": f"Already used: {value}"}],
            )
