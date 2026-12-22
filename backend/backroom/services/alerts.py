"""The daily scan that opens and resolves warranty, renewal, refresh and over-allocation alerts."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backroom.models import Alert, ConfigurationItem, Licence, LicenceSeat
from backroom.models.cmdb import HARDWARE_TYPES


def _fmt(d: date) -> str:
    return f"{d:%b} {d.day}, {d.year}"


def _message(kind: str, name: str, due: date | None, today: date, extra: str = "") -> str:
    if kind == "over_allocated":
        return f"{name} has more seats in use than were bought{extra}"
    assert due is not None
    verb = {"warranty": "Warranty on {n} {e}", "renewal": "{n} {r}", "refresh": "{n} {f}"}[kind]
    past = due < today
    return verb.format(
        n=name,
        e=("ended" if past else "ends") + f" {_fmt(due)}",
        r=("was due to renew" if past else "renews") + f" {_fmt(due)}",
        f=("was due for replacement" if past else "is due for replacement") + f" {_fmt(due)}",
    )


def scan(db: Session, lead_days: int, today: date | None = None) -> dict[str, int]:
    today = today or datetime.now(UTC).date()
    horizon = today + timedelta(days=lead_days)
    wanted: dict[tuple[str, int | None, int | None], tuple[date | None, str]] = {}

    live = ConfigurationItem.status.not_in(("retired", "disposed"))
    hw = ConfigurationItem.ci_type.in_(HARDWARE_TYPES)
    for ci in db.scalars(select(ConfigurationItem).where(live, hw, ConfigurationItem.warranty_end <= horizon)).unique():
        wanted[("warranty", ci.id, None)] = (ci.warranty_end, _message("warranty", ci.name, ci.warranty_end, today))
    for ci in db.scalars(select(ConfigurationItem).where(live, hw, ConfigurationItem.refresh_due <= horizon)).unique():
        wanted[("refresh", ci.id, None)] = (ci.refresh_due, _message("refresh", ci.name, ci.refresh_due, today))
    active = Licence.cancelled_at.is_(None)
    for lic in db.scalars(select(Licence).where(active, Licence.renewal_date <= horizon)).unique():
        wanted[("renewal", None, lic.id)] = (lic.renewal_date, _message("renewal", lic.name, lic.renewal_date, today))
    used = dict(
        db.execute(
            select(LicenceSeat.licence_id, func.count())
            .where(LicenceSeat.released_at.is_(None))
            .group_by(LicenceSeat.licence_id)
        ).all()
    )
    for lic in db.scalars(select(Licence).where(active, Licence.seats_total.is_not(None))).unique():
        n = used.get(lic.id, 0)
        if lic.seats_total is not None and n > lic.seats_total:
            wanted[("over_allocated", None, lic.id)] = (
                None,
                _message("over_allocated", lic.name, None, today, f": {n} of {lic.seats_total}"),
            )

    opened = updated = resolved = 0
    existing = {
        (a.kind, a.ci_id, a.licence_id): a for a in db.scalars(select(Alert).where(Alert.status != "done")).unique()
    }
    for key, alert in existing.items():
        if key not in wanted:
            alert.status, alert.closed_at, alert.closed_reason = "done", datetime.now(UTC), "resolved"
            resolved += 1
        else:
            due, msg = wanted[key]
            if alert.due_date != due or alert.message != msg:
                if alert.due_date != due and alert.status == "snoozed":
                    alert.status, alert.snoozed_until = "open", None
                alert.due_date, alert.message = due, msg
                updated += 1
    for key, (due, msg) in wanted.items():
        if key not in existing:
            kind, ci_id, lic_id = key
            db.add(Alert(kind=kind, ci_id=ci_id, licence_id=lic_id, due_date=due, message=msg))
            opened += 1
    db.flush()
    return {"opened": opened, "updated": updated, "resolved": resolved}
