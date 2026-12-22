"""Money view: spend by year, seat usage and the refresh forecast."""

from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import extract, select
from sqlalchemy.orm import Session

from backroom.models import ConfigurationItem, Department, Licence, LicenceSeat, Model
from backroom.models.cmdb import HARDWARE_TYPES
from backroom.services.cmdb import add_months

ZERO = Decimal(0)


def _licence_month_costs(lic: Licence, year: int) -> list[Decimal]:
    """What this licence costs in each month of the year."""
    months = [ZERO] * 12
    start = lic.start_date or date(year, 1, 1)
    end = lic.cancelled_at.date() if lic.cancelled_at else date(9999, 12, 31)
    for m in range(1, 13):
        first = date(year, m, 1)
        last = add_months(first, 1)
        if first > end or last <= start:
            continue
        if lic.billing == "monthly":
            months[m - 1] = lic.cost
        elif lic.billing == "annual":
            months[m - 1] = (lic.cost / 12).quantize(Decimal("0.01"))
        elif lic.billing == "one_time" and lic.start_date and lic.start_date.year == year and lic.start_date.month == m:
            months[m - 1] = lic.cost
    return months


def costs(db: Session, year: int) -> dict:
    by_month_hw = [ZERO] * 12
    by_month_lic = [ZERO] * 12
    by_category: dict[str, Decimal] = defaultdict(lambda: ZERO)
    by_dept: dict[int | None, Decimal] = defaultdict(lambda: ZERO)

    hw = db.scalars(
        select(ConfigurationItem).where(
            ConfigurationItem.purchase_cost.is_not(None), extract("year", ConfigurationItem.purchase_date) == year
        )
    ).unique()
    for ci in hw:
        assert ci.purchase_date is not None and ci.purchase_cost is not None
        by_month_hw[ci.purchase_date.month - 1] += ci.purchase_cost
        by_category[ci.ci_type] += ci.purchase_cost
        by_dept[ci.department_id] += ci.purchase_cost

    for lic in db.scalars(select(Licence)).unique():
        months = _licence_month_costs(lic, year)
        total = sum(months, ZERO)
        if not total:
            continue
        for i, v in enumerate(months):
            by_month_lic[i] += v
        by_category["software"] += total
        by_dept[lic.department_id] += total

    names = {d.id: d.name for d in db.scalars(select(Department))}
    hardware_total = sum(by_month_hw, ZERO)
    licence_total = sum(by_month_lic, ZERO)
    return {
        "year": year,
        "total": hardware_total + licence_total,
        "hardware": hardware_total,
        "software": licence_total,
        "by_month": [{"month": m + 1, "hardware": by_month_hw[m], "software": by_month_lic[m]} for m in range(12)],
        "by_category": sorted(
            ({"category": k, "amount": v} for k, v in by_category.items()), key=lambda x: -x["amount"]
        ),
        "by_department": sorted(
            (
                {"department_id": k, "department": names.get(k, "Unassigned") if k else "Unassigned", "amount": v}
                for k, v in by_dept.items()
            ),
            key=lambda x: -x["amount"],
        ),
    }


def seat_usage(db: Session) -> dict:
    used: dict[int, int] = defaultdict(int)
    for s in db.scalars(select(LicenceSeat).where(LicenceSeat.released_at.is_(None))).unique():
        used[s.licence_id] += 1
    rows = []
    for lic in db.scalars(select(Licence).where(Licence.cancelled_at.is_(None))).unique():
        from backroom.services.cmdb import annual_cost

        yearly = annual_cost(lic)
        n = used.get(lic.id, 0)
        if lic.seats_total:
            per_seat = (yearly / lic.seats_total).quantize(Decimal("0.01"))
            unused = max(lic.seats_total - n, 0)
            wasted = (per_seat * unused).quantize(Decimal("0.01"))
        else:
            per_seat, unused, wasted = None, None, ZERO
        rows.append(
            {
                "licence_id": lic.id,
                "licence": lic.name,
                "product": lic.product.name,
                "seats_total": lic.seats_total,
                "seats_used": n,
                "unused": unused,
                "annual_cost": yearly,
                "cost_per_seat": per_seat,
                "wasted": wasted,
            }
        )
    rows.sort(key=lambda r: -r["wasted"])
    return {"rows": rows, "total_wasted": sum((r["wasted"] for r in rows), ZERO)}


def _quarter(d: date) -> tuple[int, int]:
    return d.year, (d.month - 1) // 3 + 1


def refresh_forecast(db: Session, quarters: int = 12, today: date | None = None) -> dict:
    today = today or datetime.now(UTC).date()
    start = _quarter(today)
    keys = []
    y, q = start
    for _ in range(quarters):
        keys.append((y, q))
        q += 1
        if q == 5:
            y, q = y + 1, 1
    buckets = {k: {"count": 0, "cost": ZERO, "unpriced": 0} for k in keys}
    overdue = {"count": 0, "cost": ZERO, "unpriced": 0}
    models = {m.id: m for m in db.scalars(select(Model))}
    items = db.scalars(
        select(ConfigurationItem).where(
            ConfigurationItem.ci_type.in_(HARDWARE_TYPES),
            ConfigurationItem.status.not_in(("retired", "disposed")),
            ConfigurationItem.refresh_due.is_not(None),
        )
    ).unique()
    for ci in items:
        assert ci.refresh_due is not None
        k = _quarter(ci.refresh_due)
        bucket = overdue if k < start else buckets.get(k)
        if bucket is None:
            continue
        price = (
            models[ci.model_id].unit_cost if ci.model_id and models[ci.model_id].unit_cost else None
        ) or ci.purchase_cost
        bucket["count"] += 1
        if price:
            bucket["cost"] += price
        else:
            bucket["unpriced"] += 1
    return {
        "overdue": overdue,
        "quarters": [{"year": y, "quarter": q, **buckets[(y, q)]} for (y, q) in keys],
    }
