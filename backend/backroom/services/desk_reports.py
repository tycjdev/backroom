"""Service desk numbers: volume, SLA attainment, backlog and time to resolve.

Days are counted in the organisation's time zone, so "Monday" means Monday in Manila, not in UTC. Merged
duplicates are left out of every figure, because they were never separate work.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Float, and_, case, cast, func, literal, select
from sqlalchemy.orm import Session

from backroom.models import Category, Group, Ticket, User
from backroom.models.desk import OPEN_STATUSES

AGE_BUCKETS = (
    ("Under a day", 0, 1),
    ("1 to 3 days", 1, 3),
    ("3 to 7 days", 3, 7),
    ("1 to 4 weeks", 7, 28),
    ("Over 4 weeks", 28, None),
)
PRIORITIES = ("p1", "p2", "p3", "p4")


def _bounds(start: date, end: date, tz: str) -> tuple[datetime, datetime]:
    zone = ZoneInfo(tz)
    lo = datetime.combine(start, time.min, zone).astimezone(UTC)
    hi = datetime.combine(end + timedelta(days=1), time.min, zone).astimezone(UTC)
    return lo, hi


def _hours(col_end, col_start):
    return cast(func.extract("epoch", col_end - col_start), Float) / 3600.0


def _pct(met: int, total: int) -> float | None:
    return round(100.0 * met / total, 1) if total else None


def desk_report(db: Session, start: date, end: date, tz: str, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    lo, hi = _bounds(start, end, tz)
    span = hi - lo
    real = Ticket.merged_into_id.is_(None)
    created_in = and_(real, Ticket.created_at >= lo, Ticket.created_at < hi)
    resolved_in = and_(real, Ticket.resolved_at >= lo, Ticket.resolved_at < hi, Ticket.resolution_code != "cancelled")

    def count(*where) -> int:
        return db.scalar(select(func.count()).select_from(Ticket).where(*where)) or 0

    prev_lo = lo - span
    totals = {
        "created": count(created_in),
        "resolved": count(resolved_in),
        "created_before": count(real, Ticket.created_at >= prev_lo, Ticket.created_at < lo),
        "resolved_before": count(
            real, Ticket.resolved_at >= prev_lo, Ticket.resolved_at < lo, Ticket.resolution_code != "cancelled"
        ),
        "open_now": count(real, Ticket.status.in_(OPEN_STATUSES)),
        "breached_open": count(real, Ticket.status.in_(OPEN_STATUSES), Ticket.resolve_breached.is_(True)),
    }

    # volume by local day
    local = lambda col: func.date(func.timezone(tz, col))  # noqa: E731
    made_day, done_day = local(Ticket.created_at), local(Ticket.resolved_at)
    made = dict(db.execute(select(made_day, func.count()).where(created_in).group_by(made_day)).all())
    done = dict(db.execute(select(done_day, func.count()).where(resolved_in).group_by(done_day)).all())
    daily = []
    day = start
    while day <= end:
        daily.append({"date": day.isoformat(), "created": made.get(day, 0), "resolved": done.get(day, 0)})
        day += timedelta(days=1)

    # SLA attainment, on tickets resolved (or first answered) in the range
    res_rows = db.execute(
        select(
            Ticket.priority,
            func.count(),
            func.count().filter(Ticket.resolve_breached.is_(False)),
            func.percentile_cont(0.5).within_group(_hours(Ticket.resolved_at, Ticket.created_at)),
            func.avg(_hours(Ticket.resolved_at, Ticket.created_at)),
        )
        .where(resolved_in, Ticket.sla_policy_id.is_not(None))
        .group_by(Ticket.priority)
    ).all()
    by_pri = {r[0]: r for r in res_rows}
    by_priority = []
    for pr in PRIORITIES:
        r = by_pri.get(pr)
        total, met = (r[1], r[2]) if r else (0, 0)
        by_priority.append(
            {
                "priority": pr,
                "resolved": total,
                "met": met,
                "pct": _pct(met, total),
                "median_hours": round(r[3], 1) if r and r[3] is not None else None,
                "mean_hours": round(r[4], 1) if r and r[4] is not None else None,
            }
        )
    res_total = sum(p["resolved"] for p in by_priority)
    res_met = sum(p["met"] for p in by_priority)
    resp = db.execute(
        select(
            func.count(),
            func.count().filter(Ticket.response_breached.is_(False)),
            func.percentile_cont(0.5).within_group(_hours(Ticket.first_response_at, Ticket.created_at)),
        ).where(
            real, Ticket.first_response_at >= lo, Ticket.first_response_at < hi, Ticket.response_due_at.is_not(None)
        )
    ).one()
    overall = db.execute(
        select(
            func.percentile_cont(0.5).within_group(_hours(Ticket.resolved_at, Ticket.created_at)),
            func.avg(_hours(Ticket.resolved_at, Ticket.created_at)),
        ).where(resolved_in)
    ).one()
    sla = {
        "resolve": {"met": res_met, "missed": res_total - res_met, "pct": _pct(res_met, res_total)},
        "response": {
            "met": resp[1],
            "missed": resp[0] - resp[1],
            "pct": _pct(resp[1], resp[0]),
            "median_hours": round(resp[2], 2) if resp[2] is not None else None,
        },
        "by_priority": by_priority,
        "median_resolve_hours": round(overall[0], 1) if overall[0] is not None else None,
        "mean_resolve_hours": round(overall[1], 1) if overall[1] is not None else None,
    }

    # backlog right now, by group and priority
    open_ = and_(real, Ticket.status.in_(OPEN_STATUSES))
    stale = Ticket.created_at < now - timedelta(days=7)
    rows = db.execute(
        select(
            Ticket.group_id,
            func.coalesce(Group.name, literal("No group")),
            *[func.count().filter(Ticket.priority == pr) for pr in PRIORITIES],
            func.count(),
            func.count().filter(stale),
            func.count().filter(Ticket.assignee_id.is_(None)),
            func.count().filter(Ticket.resolve_breached.is_(True)),
        )
        .select_from(Ticket)
        .outerjoin(Group, Group.id == Ticket.group_id)
        .where(open_)
        .group_by(Ticket.group_id, Group.name)
        .order_by(func.count().desc())
    ).all()
    backlog = [
        {
            "group_id": r[0],
            "group": r[1],
            **{pr: r[2 + i] for i, pr in enumerate(PRIORITIES)},
            "total": r[6],
            "older_than_week": r[7],
            "unassigned": r[8],
            "breached": r[9],
        }
        for r in rows
    ]
    age_days = cast(func.extract("epoch", literal(now) - Ticket.created_at), Float) / 86400.0
    bucket = case(
        *[(age_days < hi_, i) for i, (_, _, hi_) in enumerate(AGE_BUCKETS) if hi_ is not None],
        else_=len(AGE_BUCKETS) - 1,
    )
    ages = dict(db.execute(select(bucket, func.count()).where(open_).group_by(bucket)).all())
    ageing = [{"bucket": name, "count": ages.get(i, 0)} for i, (name, _, _) in enumerate(AGE_BUCKETS)]

    cat_name = func.coalesce(Category.name, literal("Uncategorised"))
    cats = db.execute(
        select(cat_name, func.count())
        .select_from(Ticket)
        .outerjoin(Category, Category.id == Ticket.category_id)
        .where(created_in)
        .group_by(cat_name)
        .order_by(func.count().desc(), cat_name)
        .limit(8)
    ).all()
    channels = db.execute(
        select(Ticket.channel, func.count()).where(created_in).group_by(Ticket.channel).order_by(func.count().desc())
    ).all()
    agents = db.execute(
        select(
            User.id,
            User.name,
            func.count(),
            func.percentile_cont(0.5).within_group(_hours(Ticket.resolved_at, Ticket.created_at)),
        )
        .join(User, User.id == Ticket.assignee_id)
        .where(resolved_in)
        .group_by(User.id, User.name)
        .order_by(func.count().desc(), User.name)
        .limit(10)
    ).all()
    return {
        "range": {"from": start.isoformat(), "to": end.isoformat(), "days": (end - start).days + 1, "timezone": tz},
        "totals": totals,
        "daily": daily,
        "sla": sla,
        "backlog": backlog,
        "ageing": ageing,
        "categories": [{"name": n, "count": c} for n, c in cats],
        "channels": [{"channel": ch, "count": c} for ch, c in channels],
        "agents": [
            {"id": i, "name": n, "resolved": c, "median_hours": round(m, 1) if m is not None else None}
            for i, n, c, m in agents
        ],
    }
