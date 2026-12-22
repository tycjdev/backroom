"""Impact analysis over the CMDB, change conflicts and the activity log for problems and changes."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from backroom.models import (
    Activity,
    Change,
    ChangeItem,
    ConfigurationItem,
    Freeze,
    Relationship,
    Ticket,
)
from backroom.models.desk import OPEN_STATUSES

SERVICE_TYPES = ("application", "business_service", "database")
MAX_DEPTH = 6


def log(
    db: Session,
    entity: str,
    entity_id: int,
    kind: str,
    author_id: int | None,
    body: str | None = None,
    data: dict | None = None,
) -> Activity:
    a = Activity(entity=entity, entity_id=entity_id, kind=kind, author_id=author_id, body=body, data=data or {})
    db.add(a)
    return a


@dataclass
class Graph:
    nodes: dict[int, int] = field(default_factory=dict)  # ci id -> signed depth (negative = upstream)
    edges: set[tuple[int, int, str]] = field(default_factory=set)  # (source, target, kind)


def walk(
    db: Session, roots: list[int], direction: str, graph: Graph | None = None, max_depth: int = MAX_DEPTH
) -> Graph:
    """Breadth-first walk of relationships.

    A relationship reads "source relies on target". Downstream of X is everything that relies on X, directly or
    through others; upstream of X is everything X relies on.
    """
    g = graph or Graph()
    sign = 1 if direction == "down" else -1
    for r in roots:
        g.nodes.setdefault(r, 0)
    frontier = set(roots)
    depth = 0
    while frontier and depth < max_depth:
        depth += 1
        if direction == "down":
            rows = db.execute(
                select(Relationship.source_id, Relationship.target_id, Relationship.kind).where(
                    Relationship.target_id.in_(frontier)
                )
            ).all()
            nxt = {s for s, _, _ in rows}
        else:
            rows = db.execute(
                select(Relationship.source_id, Relationship.target_id, Relationship.kind).where(
                    Relationship.source_id.in_(frontier)
                )
            ).all()
            nxt = {t for _, t, _ in rows}
        for s, t, k in rows:
            g.edges.add((s, t, k))
        fresh = {n for n in nxt if n not in g.nodes}
        for n in fresh:
            g.nodes[n] = sign * depth
        frontier = fresh
    return g


def impacted_services(db: Session, ci_ids: list[int]) -> list[ConfigurationItem]:
    """Business services and applications that rely on any of these items, including the items themselves."""
    if not ci_ids:
        return []
    g = walk(db, ci_ids, "down")
    items = db.scalars(select(ConfigurationItem).where(ConfigurationItem.id.in_(list(g.nodes)))).unique().all()
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    return sorted(
        [c for c in items if c.ci_type in SERVICE_TYPES], key=lambda c: (rank.get(c.criticality or "", 4), c.name)
    )


def open_incidents_on(db: Session, ci_ids: list[int]) -> list[Ticket]:
    if not ci_ids:
        return []
    return list(
        db.scalars(
            select(Ticket)
            .where(Ticket.ci_id.in_(ci_ids), Ticket.status.in_(OPEN_STATUSES))
            .order_by(Ticket.priority, Ticket.number)
        ).unique()
    )


def change_items(db: Session, change_id: int) -> list[int]:
    return list(db.scalars(select(ChangeItem.ci_id).where(ChangeItem.change_id == change_id)))


@dataclass
class Conflict:
    kind: str  # "change" or "freeze"
    title: str
    detail: str
    ref: str | None = None
    number: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None


def conflicts(db: Session, ch: Change) -> list[Conflict]:
    """Other changes in the same window that touch the same items or services, and freezes it falls in."""
    if ch.planned_start is None or ch.planned_end is None:
        return []
    out: list[Conflict] = []
    for f in db.scalars(
        select(Freeze)
        .where(Freeze.starts_at < ch.planned_end, Freeze.ends_at > ch.planned_start)
        .order_by(Freeze.starts_at)
    ):
        out.append(
            Conflict(
                "freeze", f.name, f.note or "No changes during this freeze.", starts_at=f.starts_at, ends_at=f.ends_at
            )
        )
    mine = change_items(db, ch.id)
    my_reach = set(walk(db, mine, "down").nodes) if mine else set()
    others = db.scalars(
        select(Change).where(
            Change.id != ch.id,
            Change.status.in_(("awaiting_approval", "approved", "in_progress")),
            and_(Change.planned_start < ch.planned_end, Change.planned_end > ch.planned_start),
        )
    ).unique()
    for o in others:
        theirs = change_items(db, o.id)
        shared = set(mine) & set(theirs)
        reach = set(walk(db, theirs, "down").nodes) if theirs else set()
        overlap_services = (my_reach & reach) - shared
        if not shared and not overlap_services:
            continue
        names = db.scalars(
            select(ConfigurationItem.name).where(ConfigurationItem.id.in_(shared or overlap_services))
        ).all()
        what = ", ".join(sorted(names)[:3]) + ("…" if len(names) > 3 else "")
        detail = f"Also changes {what}" if shared else f"Both affect {what}"
        out.append(Conflict("change", o.title, detail, o.ref, o.number, o.planned_start, o.planned_end))
    return out


def in_freeze(db: Session, start: datetime | None, end: datetime | None) -> bool:
    if start is None or end is None:
        return False
    return (
        db.scalar(select(Freeze.id).where(or_(and_(Freeze.starts_at < end, Freeze.ends_at > start))).limit(1))
        is not None
    )
