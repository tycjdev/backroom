"""Problems, changes with approvals and freezes, and CMDB impact analysis."""

from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import Field, field_validator, model_validator
from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.orm import Session

from backroom.api.common import Page, Schema, paginate
from backroom.api.schemas_cmdb import CIRef
from backroom.api.schemas_core import UserRef
from backroom.auth import DB, STAFF, Principal, require
from backroom.errors import Problem as ProblemError
from backroom.errors import conflict, not_found
from backroom.models import (
    Activity,
    Change,
    ChangeApproval,
    ChangeItem,
    ConfigurationItem,
    Freeze,
    Group,
    KbArticle,
    KbVersion,
    Problem,
    Ticket,
    User,
)
from backroom.models.desk import OPEN_STATUSES, PRIORITIES
from backroom.models.itil import CHANGE_TYPES, PROBLEM_OPEN, PROBLEM_STATUSES, RISKS
from backroom.services import audit, automation, desk, itil

router = APIRouter(tags=["problems and changes"])
Staff = Annotated[Principal, Depends(require(*STAFF))]
Agent = Annotated[Principal, Depends(require("agent"))]
Approver = Annotated[Principal, Depends(require("approver"))]
Admin = Annotated[Principal, Depends(require())]


def _one_of(values: tuple[str, ...], label: str):
    def f(v):
        if v is not None and v not in values:
            raise ValueError(f"{label} must be one of: {', '.join(values)}")
        return v

    return f


class GroupRef(Schema):
    id: int
    name: str


class ActivityOut(Schema):
    id: int
    kind: str
    author: UserRef | None
    body: str | None
    data: dict[str, Any]
    created_at: datetime


class NoteIn(Schema):
    body: str = Field(min_length=1, max_length=20000)


def _activity(db: Session, entity: str, entity_id: int) -> list[Activity]:
    return list(
        db.scalars(
            select(Activity).where(Activity.entity == entity, Activity.entity_id == entity_id).order_by(Activity.id)
        ).unique()
    )


def _check_people(db: Session, assignee_id: int | None, group_id: int | None) -> None:
    if group_id is not None and db.get(Group, group_id) is None:
        raise ProblemError(
            422,
            "That group doesn't exist.",
            code="bad_reference",
            errors=[{"field": "group_id", "message": "Unknown group"}],
        )
    if assignee_id is not None:
        u = db.get(User, assignee_id)
        if u is None or not u.is_active or not u.has_role("admin", "agent"):
            raise ProblemError(
                422,
                "Only active agents can own this.",
                code="bad_assignee",
                errors=[{"field": "assignee_id", "message": "Not an agent"}],
            )


def _check_ci(db: Session, ci_id: int | None) -> None:
    if ci_id is not None and db.get(ConfigurationItem, ci_id) is None:
        raise ProblemError(
            422,
            "That item doesn't exist.",
            code="bad_reference",
            errors=[{"field": "ci_id", "message": "Unknown item"}],
        )


# ======================================================================== problems


class ProblemRow(Schema):
    id: int
    number: int
    ref: str
    title: str
    status: str
    priority: str
    assignee: UserRef | None
    group: GroupRef | None
    ci: CIRef | None
    created_at: datetime
    updated_at: datetime
    incident_count: int = 0


class ProblemOut(ProblemRow):
    description: str
    root_cause: str | None
    workaround: str | None
    fix: str | None
    kb_article_id: int | None
    resolved_at: datetime | None
    closed_at: datetime | None


class ProblemIn(Schema):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=50000)
    priority: str = "p3"
    assignee_id: int | None = None
    group_id: int | None = None
    ci_id: int | None = None
    ticket_numbers: list[int] = []
    _p = field_validator("priority")(_one_of(PRIORITIES, "Priority"))


class ProblemUpdate(Schema):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=50000)
    priority: str | None = None
    status: str | None = None
    assignee_id: int | None = None
    group_id: int | None = None
    ci_id: int | None = None
    root_cause: str | None = Field(default=None, max_length=50000)
    workaround: str | None = Field(default=None, max_length=50000)
    fix: str | None = Field(default=None, max_length=50000)
    _p = field_validator("priority")(_one_of(PRIORITIES, "Priority"))
    _s = field_validator("status")(_one_of(PROBLEM_STATUSES, "Status"))


def _incident_counts(db: Session, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    rows = db.execute(
        select(Ticket.problem_id, func.count()).where(Ticket.problem_id.in_(ids)).group_by(Ticket.problem_id)
    ).all()
    return dict(rows)


def _problem_out(db: Session, p: Problem, schema=ProblemOut) -> dict:
    return {
        **schema.model_validate(p).model_dump(exclude={"incident_count"}),
        "incident_count": _incident_counts(db, [p.id]).get(p.id, 0),
    }


def _get_problem(db: Session, number: int, lock: bool = False) -> Problem:
    stmt = select(Problem).where(Problem.number == number)
    if lock:
        stmt = stmt.with_for_update(of=Problem)
    p = db.scalars(stmt).unique().first()
    if p is None:
        raise not_found("That problem")
    return p


def _link_tickets(db: Session, prb: Problem, numbers: list[int], actor: Principal) -> list[Ticket]:
    linked = []
    for n in dict.fromkeys(numbers):
        t = db.scalars(select(Ticket).where(Ticket.number == n).with_for_update(of=Ticket)).unique().first()
        if t is None:
            raise ProblemError(
                422,
                f"There's no ticket {n}.",
                code="bad_reference",
                errors=[{"field": "ticket_numbers", "message": f"Unknown ticket {n}"}],
            )
        if t.ticket_type != "incident":
            raise ProblemError(422, f"{t.ref} is a request. Only incidents link to problems.", code="not_incident")
        if t.problem_id == prb.id:
            continue
        t.problem_id = prb.id
        desk.add_event(
            db,
            t,
            "system",
            actor.id,
            None,
            False,
            {"problem": prb.ref, "problem_number": prb.number, "title": prb.title},
        )
        linked.append(t)
    if linked:
        itil.log(db, "problem", prb.id, "linked", actor.id, None, {"tickets": [t.ref for t in linked]})
    return linked


@router.get("/problems", response_model=Page[ProblemRow])
def list_problems(
    db: DB, _: Staff, state: str = "open", q: str | None = None, limit: int = 50, cursor: str | None = None
) -> dict:
    stmt = select(Problem)
    if state == "open":
        stmt = stmt.where(Problem.status.in_(PROBLEM_OPEN))
    elif state == "known_error":
        stmt = stmt.where(Problem.status == "known_error")
    elif state == "closed":
        stmt = stmt.where(Problem.status.in_(("resolved", "closed")))
    if q:
        term = q.strip()
        num = term.upper().removeprefix("PRB-")
        conds = [Problem.title.ilike(f"%{term}%"), Problem.description.ilike(f"%{term}%")]
        if num.isdigit():
            conds.append(Problem.number == int(num))
        stmt = stmt.where(or_(*conds))
    order = {"p1": 1, "p2": 2, "p3": 3, "p4": 4}
    stmt = stmt.order_by(case(order, value=Problem.priority), Problem.number.desc())
    page = paginate(db, stmt, limit, cursor, ProblemRow)
    counts = _incident_counts(db, [r.id for r in page["items"]])
    page["items"] = [
        {**r.model_dump(exclude={"incident_count"}), "incident_count": counts.get(r.id, 0)} for r in page["items"]
    ]
    return page


@router.post("/problems", response_model=ProblemOut, status_code=201)
def create_problem(body: ProblemIn, db: DB, actor: Agent) -> dict:
    _check_people(db, body.assignee_id, body.group_id)
    _check_ci(db, body.ci_id)
    prb = Problem(
        title=body.title.strip(),
        description=body.description,
        priority=body.priority,
        assignee_id=body.assignee_id,
        group_id=body.group_id,
        ci_id=body.ci_id,
        created_by_id=actor.id,
        status="investigating" if body.assignee_id else "new",
    )
    db.add(prb)
    db.flush()
    db.refresh(prb)
    itil.log(db, "problem", prb.id, "created", actor.id)
    _link_tickets(db, prb, body.ticket_numbers, actor)
    audit.record(db, actor, "create", "problem", prb.number, f"Opened {prb.ref}: {prb.title}")
    if prb.assignee_id and prb.assignee_id != actor.id:
        desk.notify(
            db, {prb.assignee_id}, "assigned", f"{prb.ref} is yours: {prb.title}", None, f"/problems/{prb.number}"
        )
    automation.emit(db, "problem.created", automation.record_data("problem", prb))
    db.commit()
    db.refresh(prb)
    return _problem_out(db, prb)


@router.get("/problems/{number}", response_model=ProblemOut)
def read_problem(number: int, db: DB, _: Staff) -> dict:
    return _problem_out(db, _get_problem(db, number))


@router.patch("/problems/{number}", response_model=ProblemOut)
def update_problem(number: int, body: ProblemUpdate, db: DB, actor: Agent) -> dict:
    prb = _get_problem(db, number, lock=True)
    if prb.status == "closed":
        raise conflict("Closed problems can't change.", "closed")
    data = body.model_dump(exclude_unset=True)
    _check_people(db, data.get("assignee_id"), data.get("group_id"))
    _check_ci(db, data.get("ci_id"))
    before = audit.snapshot(prb, ["title", "status", "priority", "assignee_id", "group_id", "ci_id"])
    old_text = {k: getattr(prb, k) for k in ("root_cause", "workaround", "fix")}
    for k in ("title", "description", "priority", "root_cause", "workaround", "fix"):
        if k in data and data[k] is not None:
            setattr(prb, k, data[k].strip() if k == "title" else data[k])
    for k in ("assignee_id", "group_id", "ci_id"):
        if k in data:
            setattr(prb, k, data[k])
    new = data.get("status")
    if new and new != prb.status:
        if new == "known_error" and not (prb.workaround or "").strip():
            raise ProblemError(
                422,
                "Write the workaround before marking it a known error.",
                code="workaround_required",
                errors=[{"field": "workaround", "message": "Required for a known error"}],
            )
        if new == "resolved":
            raise ProblemError(422, "Use Resolve, so linked incidents can be closed with it.", code="use_resolve")
        if new in PROBLEM_OPEN and prb.status in ("resolved",):
            prb.resolved_at = None
        if new == "closed":
            prb.closed_at = desk.now()
        itil.log(db, "problem", prb.id, "status", actor.id, None, {"from": prb.status, "to": new})
        prb.status = new
    if prb.status == "new" and prb.assignee_id and "status" not in data:
        itil.log(db, "problem", prb.id, "status", actor.id, None, {"from": "new", "to": "investigating"})
        prb.status = "investigating"
    for k in ("root_cause", "workaround", "fix"):
        if k in data and data[k] is not None and data[k] != old_text[k]:
            itil.log(db, "problem", prb.id, "field", actor.id, None, {"field": k})
    if "assignee_id" in data and data["assignee_id"] and data["assignee_id"] != before["assignee_id"]:
        desk.notify(
            db,
            {data["assignee_id"]},
            "assigned",
            f"{prb.ref} is yours: {prb.title}",
            None,
            f"/problems/{prb.number}",
            skip=actor.id,
        )
    db.flush()
    b, a = audit.diff(before, audit.snapshot(prb, list(before)))
    if a:
        audit.record(db, actor, "update", "problem", prb.number, f"Updated {prb.ref}", b, a)
    db.commit()
    db.refresh(prb)
    return _problem_out(db, prb)


class ResolveProblemIn(Schema):
    fix: str = Field(min_length=3, max_length=50000)
    resolve_incidents: bool = True
    note: str | None = Field(default=None, max_length=5000)


@router.post("/problems/{number}/resolve", response_model=ProblemOut)
def resolve_problem(number: int, body: ResolveProblemIn, db: DB, actor: Agent) -> dict:
    prb = _get_problem(db, number, lock=True)
    if prb.status not in PROBLEM_OPEN:
        raise conflict(f"{prb.ref} is already {prb.status}.", "not_open")
    prb.fix = body.fix
    itil.log(db, "problem", prb.id, "status", actor.id, None, {"from": prb.status, "to": "resolved"})
    prb.status = "resolved"
    prb.resolved_at = desk.now()
    closed = []
    if body.resolve_incidents:
        note = (body.note or "").strip() or f"Fixed at the root ({prb.ref}): {body.fix.strip()[:500]}"
        for t in db.scalars(
            select(Ticket)
            .where(Ticket.problem_id == prb.id, Ticket.status.in_(OPEN_STATUSES))
            .with_for_update(of=Ticket)
        ).unique():
            desk.set_status(db, t, "resolved", actor.id, "fixed", note)
            desk.email_requester(
                db,
                t,
                f"Resolved: {t.title}",
                f"The underlying cause has been fixed, so we've resolved {t.ref}.\n\n{note}\n\n"
                "If it isn't fixed for you, reply and it reopens.",
            )
            closed.append(t.ref)
    itil.log(db, "problem", prb.id, "resolved", actor.id, body.fix, {"incidents_resolved": closed})
    audit.record(db, actor, "resolve", "problem", prb.number, f"Resolved {prb.ref}, closing {len(closed)} incidents")
    automation.emit(db, "problem.resolved", automation.record_data("problem", prb))
    db.commit()
    db.refresh(prb)
    return _problem_out(db, prb)


@router.get("/problems/{number}/activity", response_model=list[ActivityOut])
def problem_activity(number: int, db: DB, _: Staff) -> list[Activity]:
    return _activity(db, "problem", _get_problem(db, number).id)


@router.post("/problems/{number}/notes", response_model=ActivityOut, status_code=201)
def problem_note(number: int, body: NoteIn, db: DB, actor: Agent) -> Activity:
    prb = _get_problem(db, number)
    a = itil.log(db, "problem", prb.id, "note", actor.id, body.body.strip())
    prb.updated_at = desk.now()
    db.commit()
    db.refresh(a)
    return a


class IncidentRow(Schema):
    id: int
    number: int
    ref: str
    title: str
    status: str
    priority: str
    requester: UserRef
    created_at: datetime


class LinkIn(Schema):
    ticket_numbers: list[int] = Field(min_length=1, max_length=100)


@router.get("/problems/{number}/incidents", response_model=list[IncidentRow])
def problem_incidents(number: int, db: DB, _: Staff) -> list[Ticket]:
    prb = _get_problem(db, number)
    return list(db.scalars(select(Ticket).where(Ticket.problem_id == prb.id).order_by(Ticket.number.desc())).unique())


@router.post("/problems/{number}/incidents", response_model=list[IncidentRow])
def link_incidents(number: int, body: LinkIn, db: DB, actor: Agent) -> list[Ticket]:
    prb = _get_problem(db, number, lock=True)
    _link_tickets(db, prb, body.ticket_numbers, actor)
    db.commit()
    return problem_incidents(number, db, actor)


@router.delete("/problems/{number}/incidents/{ticket_number}", status_code=204)
def unlink_incident(number: int, ticket_number: int, db: DB, actor: Agent) -> None:
    prb = _get_problem(db, number)
    t = db.scalars(select(Ticket).where(Ticket.number == ticket_number, Ticket.problem_id == prb.id)).unique().first()
    if t is None:
        raise not_found("That link")
    t.problem_id = None
    itil.log(db, "problem", prb.id, "unlinked", actor.id, None, {"tickets": [t.ref]})
    db.commit()


@router.post("/tickets/{number}/problem", response_model=ProblemOut, status_code=201)
def problem_from_ticket(number: int, db: DB, actor: Agent) -> dict:
    """Starts a problem from an incident and links the two."""
    t = db.scalars(select(Ticket).where(Ticket.number == number)).unique().first()
    if t is None:
        raise not_found("That ticket")
    if t.problem_id:
        raise conflict("This incident is already linked to a problem.", "already_linked")
    body = ProblemIn(
        title=t.title,
        description=t.description,
        priority=t.priority if t.priority != "p4" else "p3",
        assignee_id=actor.id if actor.has("admin", "agent") else None,
        group_id=t.group_id,
        ci_id=t.ci_id,
        ticket_numbers=[t.number],
    )
    return create_problem(body, db, actor)


@router.post("/problems/{number}/publish-workaround", response_model=ProblemOut)
def publish_workaround(number: int, db: DB, actor: Agent) -> dict:
    """Turns the workaround into a knowledge article draft, so the desk and the portal can find it."""
    prb = _get_problem(db, number, lock=True)
    if not (prb.workaround or "").strip():
        raise ProblemError(422, "There's no workaround to publish yet.", code="workaround_required")
    body = (
        f"## Symptoms\n\n{prb.description or prb.title}\n\n## Workaround\n\n{prb.workaround}\n\n"
        f"IT is working on a permanent fix under {prb.ref}.\n"
    )
    art = db.get(KbArticle, prb.kb_article_id) if prb.kb_article_id else None
    if art is None:
        art = KbArticle(title=prb.title, body=body, status="draft", author_id=actor.id, version=1)
        db.add(art)
        db.flush()
        db.add(KbVersion(article_id=art.id, version=1, title=art.title, body=art.body, author_id=actor.id))
        prb.kb_article_id = art.id
    elif art.body != body:
        art.version += 1
        art.body = body
        db.add(KbVersion(article_id=art.id, version=art.version, title=art.title, body=art.body, author_id=actor.id))
    itil.log(db, "problem", prb.id, "published", actor.id, None, {"article_id": art.id})
    db.commit()
    db.refresh(prb)
    return _problem_out(db, prb)


# ======================================================================== changes


class ApprovalOut(Schema):
    id: int
    approver: UserRef
    round: int
    decision: str
    comment: str | None
    decided_at: datetime | None


class ChangeRow(Schema):
    id: int
    number: int
    ref: str
    title: str
    change_type: str
    status: str
    risk: str
    planned_start: datetime | None
    planned_end: datetime | None
    assignee: UserRef | None
    group: GroupRef | None
    updated_at: datetime


class ProblemRef(Schema):
    id: int
    number: int
    ref: str
    title: str


class ChangeOut(ChangeRow):
    reason: str
    plan: str
    backout: str
    test_plan: str
    actual_start: datetime | None
    actual_end: datetime | None
    created_by: UserRef | None
    problem: ProblemRef | None
    outcome_note: str | None
    created_at: datetime
    items: list[CIRef] = []
    approvals: list[ApprovalOut] = []


class ChangeIn(Schema):
    title: str = Field(min_length=3, max_length=200)
    change_type: str = "normal"
    risk: str = "medium"
    reason: str = Field(default="", max_length=20000)
    plan: str = Field(default="", max_length=50000)
    backout: str = Field(default="", max_length=50000)
    test_plan: str = Field(default="", max_length=50000)
    planned_start: datetime | None = None
    planned_end: datetime | None = None
    assignee_id: int | None = None
    group_id: int | None = None
    problem_number: int | None = None
    ci_ids: list[int] = Field(default=[], max_length=200)
    _t = field_validator("change_type")(_one_of(CHANGE_TYPES, "Type"))
    _r = field_validator("risk")(_one_of(RISKS, "Risk"))

    @model_validator(mode="after")
    def _window(self):
        for v in (self.planned_start, self.planned_end):
            if v is not None and v.tzinfo is None:
                raise ValueError("Times need a time zone")
        if self.planned_start and self.planned_end and self.planned_end <= self.planned_start:
            raise ValueError("The window has to end after it starts")
        return self


class ChangeUpdate(ChangeIn):
    title: str | None = Field(default=None, min_length=3, max_length=200)  # type: ignore[assignment]
    change_type: str | None = None  # type: ignore[assignment]
    risk: str | None = None  # type: ignore[assignment]
    reason: str | None = None  # type: ignore[assignment]
    plan: str | None = None  # type: ignore[assignment]
    backout: str | None = None  # type: ignore[assignment]
    test_plan: str | None = None  # type: ignore[assignment]
    ci_ids: list[int] | None = None  # type: ignore[assignment]


REAPPROVE_FIELDS = ("planned_start", "planned_end", "risk", "plan", "backout", "change_type")


def _get_change(db: Session, number: int, lock: bool = False) -> Change:
    stmt = select(Change).where(Change.number == number)
    if lock:
        stmt = stmt.with_for_update(of=Change)
    ch = db.scalars(stmt).unique().first()
    if ch is None:
        raise not_found("That change")
    return ch


def _current_round(db: Session, ch: Change) -> int:
    return db.scalar(select(func.max(ChangeApproval.round)).where(ChangeApproval.change_id == ch.id)) or 0


def _change_out(db: Session, ch: Change) -> dict:
    ids = itil.change_items(db, ch.id)
    items = (
        db.scalars(select(ConfigurationItem).where(ConfigurationItem.id.in_(ids)).order_by(ConfigurationItem.name))
        .unique()
        .all()
        if ids
        else []
    )
    rnd = _current_round(db, ch)
    approvals = (
        db.scalars(
            select(ChangeApproval)
            .where(ChangeApproval.change_id == ch.id, ChangeApproval.round == rnd)
            .order_by(ChangeApproval.id)
        )
        .unique()
        .all()
        if rnd
        else []
    )
    base = ChangeOut.model_validate(ch).model_dump(exclude={"items", "approvals"})
    return {
        **base,
        "items": [CIRef.model_validate(c) for c in items],
        "approvals": [ApprovalOut.model_validate(a) for a in approvals],
    }


def _set_items(db: Session, ch: Change, ci_ids: list[int]) -> bool:
    ids = list(dict.fromkeys(ci_ids))
    found = set(db.scalars(select(ConfigurationItem.id).where(ConfigurationItem.id.in_(ids)))) if ids else set()
    missing = [i for i in ids if i not in found]
    if missing:
        raise ProblemError(
            422,
            "Some items don't exist.",
            code="bad_reference",
            errors=[{"field": "ci_ids", "message": f"Unknown: {missing}"}],
        )
    old = set(itil.change_items(db, ch.id))
    if old == set(ids):
        return False
    db.execute(delete(ChangeItem).where(ChangeItem.change_id == ch.id))
    for i in ids:
        db.add(ChangeItem(change_id=ch.id, ci_id=i))
    return True


def _problem_id(db: Session, number: int | None) -> int | None:
    if number is None:
        return None
    prb = db.scalars(select(Problem).where(Problem.number == number)).unique().first()
    if prb is None:
        raise ProblemError(
            422,
            "That problem doesn't exist.",
            code="bad_reference",
            errors=[{"field": "problem_number", "message": "Unknown problem"}],
        )
    return prb.id


@router.get("/changes", response_model=Page[ChangeRow])
def list_changes(
    db: DB,
    _: Staff,
    state: str = "active",
    q: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    ci_id: int | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    stmt = select(Change)
    if state == "active":
        stmt = stmt.where(Change.status.in_(("draft", "awaiting_approval", "approved", "in_progress")))
    elif state == "awaiting_approval":
        stmt = stmt.where(Change.status == "awaiting_approval")
    elif state == "done":
        stmt = stmt.where(Change.status.in_(("completed", "failed", "cancelled", "rejected")))
    elif state == "scheduled":
        stmt = stmt.where(Change.status.in_(("awaiting_approval", "approved", "in_progress", "completed", "failed")))
    if start and end:
        stmt = stmt.where(Change.planned_start < end, Change.planned_end > start)
    if ci_id:
        stmt = stmt.where(Change.id.in_(select(ChangeItem.change_id).where(ChangeItem.ci_id == ci_id)))
    if q:
        term = q.strip()
        num = term.upper().removeprefix("CHG-")
        conds = [Change.title.ilike(f"%{term}%")]
        if num.isdigit():
            conds.append(Change.number == int(num))
        stmt = stmt.where(or_(*conds))
    stmt = stmt.order_by(Change.planned_start.asc().nulls_last(), Change.number.desc())
    return paginate(db, stmt, limit if not (start and end) else 200, cursor, ChangeRow)


@router.post("/changes", response_model=ChangeOut, status_code=201)
def create_change(body: ChangeIn, db: DB, actor: Agent) -> dict:
    _check_people(db, body.assignee_id, body.group_id)
    data = body.model_dump(exclude={"ci_ids", "problem_number"})
    ch = Change(
        **{**data, "title": body.title.strip()}, created_by_id=actor.id, problem_id=_problem_id(db, body.problem_number)
    )
    db.add(ch)
    db.flush()
    db.refresh(ch)
    _set_items(db, ch, body.ci_ids)
    itil.log(db, "change", ch.id, "created", actor.id)
    if ch.problem_id:
        itil.log(
            db,
            "problem",
            ch.problem_id,
            "change",
            actor.id,
            None,
            {"change": ch.ref, "number": ch.number, "title": ch.title},
        )
    audit.record(db, actor, "create", "change", ch.number, f"Drafted {ch.ref}: {ch.title}")
    db.commit()
    db.refresh(ch)
    return _change_out(db, ch)


@router.get("/changes/{number}", response_model=ChangeOut)
def read_change(number: int, db: DB, _: Staff) -> dict:
    return _change_out(db, _get_change(db, number))


def _reopen_approval(db: Session, ch: Change, actor: Principal, why: str) -> None:
    """A material edit after approval sends the change back to its approvers."""
    rnd = _current_round(db, ch)
    approvers = list(
        db.scalars(
            select(ChangeApproval.approver_id).where(ChangeApproval.change_id == ch.id, ChangeApproval.round == rnd)
        )
    )
    if ch.change_type == "standard" or not approvers:
        return
    for uid in approvers:
        db.add(ChangeApproval(change_id=ch.id, approver_id=uid, round=rnd + 1))
    itil.log(
        db, "change", ch.id, "status", actor.id, why, {"from": ch.status, "to": "awaiting_approval", "round": rnd + 1}
    )
    ch.status = "awaiting_approval"
    desk.notify(
        db,
        set(approvers),
        "approval",
        f"{ch.ref} changed and needs your approval again",
        ch.title,
        f"/changes/{ch.number}",
        skip=actor.id,
    )


@router.patch("/changes/{number}", response_model=ChangeOut)
def update_change(number: int, body: ChangeUpdate, db: DB, actor: Agent) -> dict:
    ch = _get_change(db, number, lock=True)
    if ch.status not in ("draft", "awaiting_approval", "approved", "rejected"):
        raise conflict(f"{ch.ref} is {ch.status.replace('_', ' ')} and can't be edited.", "locked")
    data = body.model_dump(exclude_unset=True)
    _check_people(db, data.get("assignee_id"), data.get("group_id"))
    start = data.get("planned_start", ch.planned_start)
    end = data.get("planned_end", ch.planned_end)
    if start and end and end <= start:
        raise ProblemError(
            422,
            "The window has to end after it starts.",
            code="validation",
            errors=[{"field": "planned_end", "message": "Must be after the start"}],
        )
    before = audit.snapshot(
        ch,
        ["title", "change_type", "risk", "planned_start", "planned_end", "assignee_id", "group_id", "plan", "backout"],
    )
    material = False
    for k, v in data.items():
        if k in ("ci_ids", "problem_number"):
            continue
        if k in ("assignee_id", "group_id", "planned_start", "planned_end") or v is not None:
            if getattr(ch, k) != v and k in REAPPROVE_FIELDS:
                material = True
            setattr(ch, k, v.strip() if k == "title" and v else v)
    if "problem_number" in data:
        ch.problem_id = _problem_id(db, data["problem_number"])
    if data.get("ci_ids") is not None and _set_items(db, ch, data["ci_ids"]):
        material = True
    if material and ch.status in ("approved", "awaiting_approval"):
        _reopen_approval(db, ch, actor, "Edited after it was sent for approval")
    db.flush()
    b, a = audit.diff(before, audit.snapshot(ch, list(before)))
    if a:
        audit.record(db, actor, "update", "change", ch.number, f"Edited {ch.ref}", b, a)
    db.commit()
    db.refresh(ch)
    return _change_out(db, ch)


class SubmitIn(Schema):
    approver_ids: list[int] = Field(default=[], max_length=20)


@router.post("/changes/{number}/submit", response_model=ChangeOut)
def submit_change(number: int, body: SubmitIn, db: DB, actor: Agent) -> dict:
    ch = _get_change(db, number, lock=True)
    if ch.status not in ("draft", "rejected"):
        raise conflict(f"{ch.ref} has already been sent.", "not_draft")
    missing = []
    if not ch.planned_start or not ch.planned_end:
        missing.append({"field": "planned_start", "message": "Set when it happens"})
    if not ch.plan.strip():
        missing.append({"field": "plan", "message": "Say what you'll do"})
    if ch.change_type != "standard" and not ch.backout.strip():
        missing.append({"field": "backout", "message": "Say how you'd undo it"})
    if not itil.change_items(db, ch.id):
        missing.append({"field": "ci_ids", "message": "Pick at least one item it touches"})
    if missing:
        raise ProblemError(
            422, "A few things are needed before it can go for approval.", code="incomplete", errors=missing
        )
    if ch.change_type == "standard":
        itil.log(
            db,
            "change",
            ch.id,
            "status",
            actor.id,
            "Standard change, approved in advance",
            {"from": ch.status, "to": "approved"},
        )
        ch.status = "approved"
    else:
        ids = list(dict.fromkeys(body.approver_ids))
        if not ids:
            raise ProblemError(
                422,
                "Pick who approves it.",
                code="incomplete",
                errors=[{"field": "approver_ids", "message": "At least one approver"}],
            )
        for uid in ids:
            u = db.get(User, uid)
            if u is None or not u.is_active or not u.has_role("admin", "approver"):
                raise ProblemError(
                    422,
                    "Approvers need the approver role.",
                    code="bad_approver",
                    errors=[{"field": "approver_ids", "message": f"{u.name if u else uid} can't approve"}],
                )
            if uid in (ch.created_by_id, ch.assignee_id) or uid == actor.id:
                raise ProblemError(
                    422,
                    f"{u.name} is working on this change, so someone else has to approve it.",
                    code="self_approval",
                    errors=[{"field": "approver_ids", "message": "Not independent"}],
                )
        rnd = _current_round(db, ch) + 1
        for uid in ids:
            db.add(ChangeApproval(change_id=ch.id, approver_id=uid, round=rnd))
        itil.log(
            db, "change", ch.id, "status", actor.id, None, {"from": ch.status, "to": "awaiting_approval", "round": rnd}
        )
        ch.status = "awaiting_approval"
        desk.notify(
            db,
            set(ids),
            "approval",
            f"Approve {ch.ref}? {ch.title}",
            f"Planned {ch.planned_start:%b %d, %H:%M} UTC",
            f"/changes/{ch.number}",
        )
    audit.record(db, actor, "submit", "change", ch.number, f"Sent {ch.ref} for approval")
    automation.emit(
        db,
        "change.submitted" if ch.status == "awaiting_approval" else "change.approved",
        automation.record_data("change", ch),
    )
    db.commit()
    db.refresh(ch)
    return _change_out(db, ch)


class DecisionIn(Schema):
    decision: str
    comment: str | None = Field(default=None, max_length=5000)
    _d = field_validator("decision")(_one_of(("approved", "rejected"), "Decision"))

    @model_validator(mode="after")
    def _why(self):
        if self.decision == "rejected" and not (self.comment or "").strip():
            raise ValueError("Say why you're rejecting it")
        return self


@router.post("/changes/{number}/decide", response_model=ChangeOut)
def decide_change(number: int, body: DecisionIn, db: DB, actor: Approver) -> dict:
    ch = _get_change(db, number, lock=True)
    if ch.status != "awaiting_approval":
        raise conflict(f"{ch.ref} isn't waiting for approval.", "not_awaiting")
    rnd = _current_round(db, ch)
    mine = (
        db.scalars(
            select(ChangeApproval).where(
                ChangeApproval.change_id == ch.id, ChangeApproval.round == rnd, ChangeApproval.approver_id == actor.id
            )
        )
        .unique()
        .first()
    )
    if mine is None:
        raise ProblemError(403, "You're not an approver on this change.", code="forbidden")
    if mine.decision != "pending":
        raise conflict("You've already decided.", "decided")
    mine.decision, mine.comment, mine.decided_at = body.decision, (body.comment or "").strip() or None, desk.now()
    db.flush()
    all_ = (
        db.scalars(select(ChangeApproval).where(ChangeApproval.change_id == ch.id, ChangeApproval.round == rnd))
        .unique()
        .all()
    )
    itil.log(db, "change", ch.id, "decision", actor.id, mine.comment, {"decision": body.decision})
    outcome = None
    if body.decision == "rejected":
        outcome = "rejected"
    elif ch.change_type == "emergency" or all(a.decision == "approved" for a in all_):
        outcome = "approved"
    if outcome:
        itil.log(db, "change", ch.id, "status", actor.id, None, {"from": ch.status, "to": outcome})
        ch.status = outcome
        who = {i for i in (ch.assignee_id, ch.created_by_id) if i}
        desk.notify(
            db,
            who,
            "decision",
            f"{ch.ref} was {outcome}",
            mine.comment or ch.title,
            f"/changes/{ch.number}",
            skip=actor.id,
        )
    audit.record(db, actor, body.decision, "change", ch.number, f"{body.decision.capitalize()} {ch.ref}")
    if ch.status in ("approved", "rejected"):
        automation.emit(db, f"change.{ch.status}", automation.record_data("change", ch))
    db.commit()
    db.refresh(ch)
    return _change_out(db, ch)


class OutcomeIn(Schema):
    outcome: str
    note: str | None = Field(default=None, max_length=20000)
    _o = field_validator("outcome")(_one_of(("completed", "failed"), "Outcome"))

    @model_validator(mode="after")
    def _why(self):
        if self.outcome == "failed" and not (self.note or "").strip():
            raise ValueError("Say what happened and whether you backed it out")
        return self


@router.post("/changes/{number}/start", response_model=ChangeOut)
def start_change(number: int, db: DB, actor: Agent) -> dict:
    ch = _get_change(db, number, lock=True)
    if ch.status != "approved":
        raise conflict("Only approved changes can start.", "not_approved")
    ch.actual_start = desk.now()
    itil.log(db, "change", ch.id, "status", actor.id, None, {"from": ch.status, "to": "in_progress"})
    ch.status = "in_progress"
    db.commit()
    db.refresh(ch)
    return _change_out(db, ch)


@router.post("/changes/{number}/finish", response_model=ChangeOut)
def finish_change(number: int, body: OutcomeIn, db: DB, actor: Agent) -> dict:
    ch = _get_change(db, number, lock=True)
    if ch.status != "in_progress":
        raise conflict("Start the change before you finish it.", "not_started")
    ch.actual_end = desk.now()
    ch.outcome_note = (body.note or "").strip() or None
    itil.log(db, "change", ch.id, "status", actor.id, ch.outcome_note, {"from": ch.status, "to": body.outcome})
    ch.status = body.outcome
    if ch.problem_id:
        itil.log(
            db,
            "problem",
            ch.problem_id,
            "change",
            actor.id,
            None,
            {"change": ch.ref, "number": ch.number, "title": ch.title, "outcome": body.outcome},
        )
    audit.record(db, actor, body.outcome, "change", ch.number, f"{ch.ref} {body.outcome}")
    automation.emit(db, f"change.{ch.status}", automation.record_data("change", ch))
    db.commit()
    db.refresh(ch)
    return _change_out(db, ch)


class CancelIn(Schema):
    note: str | None = Field(default=None, max_length=5000)


@router.post("/changes/{number}/cancel", response_model=ChangeOut)
def cancel_change(number: int, body: CancelIn, db: DB, actor: Agent) -> dict:
    ch = _get_change(db, number, lock=True)
    if ch.status not in ("draft", "awaiting_approval", "approved", "rejected"):
        raise conflict(f"{ch.ref} can't be cancelled now.", "locked")
    itil.log(
        db,
        "change",
        ch.id,
        "status",
        actor.id,
        (body.note or "").strip() or None,
        {"from": ch.status, "to": "cancelled"},
    )
    ch.status = "cancelled"
    db.commit()
    db.refresh(ch)
    return _change_out(db, ch)


@router.get("/changes/{number}/activity", response_model=list[ActivityOut])
def change_activity(number: int, db: DB, _: Staff) -> list[Activity]:
    return _activity(db, "change", _get_change(db, number).id)


@router.post("/changes/{number}/notes", response_model=ActivityOut, status_code=201)
def change_note(
    number: int, body: NoteIn, db: DB, actor: Annotated[Principal, Depends(require("agent", "approver"))]
) -> Activity:
    ch = _get_change(db, number)
    a = itil.log(db, "change", ch.id, "note", actor.id, body.body.strip())
    ch.updated_at = desk.now()
    db.commit()
    db.refresh(a)
    return a


class ConflictOut(Schema):
    kind: str
    title: str
    detail: str
    ref: str | None
    number: int | None
    starts_at: datetime | None
    ends_at: datetime | None


@router.get("/changes/{number}/conflicts", response_model=list[ConflictOut])
def change_conflicts(number: int, db: DB, _: Staff) -> list:
    return itil.conflicts(db, _get_change(db, number))


class ImpactOut(Schema):
    services: list[CIRef]
    incidents: list[IncidentRow]


@router.get("/changes/{number}/impact", response_model=ImpactOut)
def change_impact(number: int, db: DB, _: Staff) -> dict:
    ids = itil.change_items(db, _get_change(db, number).id)
    return {"services": itil.impacted_services(db, ids), "incidents": itil.open_incidents_on(db, ids)}


class PendingApproval(Schema):
    change: ChangeRow
    requested_at: datetime


@router.get("/me/approvals", response_model=list[PendingApproval])
def my_approvals(db: DB, actor: Annotated[Principal, Depends(require("approver"))]) -> list[dict]:
    rows = (
        db.execute(
            select(ChangeApproval, Change)
            .join(Change, Change.id == ChangeApproval.change_id)
            .where(
                ChangeApproval.approver_id == actor.id,
                ChangeApproval.decision == "pending",
                Change.status == "awaiting_approval",
            )
            .order_by(Change.planned_start)
        )
        .unique()
        .all()
    )
    out = []
    for a, ch in rows:
        if a.round == _current_round(db, ch):
            out.append({"change": ChangeRow.model_validate(ch), "requested_at": a.created_at})
    return out


# ---- freezes ------------------------------------------------------------------------------------


class FreezeIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    starts_at: datetime
    ends_at: datetime
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _order(self):
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise ValueError("Times need a time zone")
        if self.ends_at <= self.starts_at:
            raise ValueError("A freeze has to end after it starts")
        if self.ends_at - self.starts_at > timedelta(days=62):
            raise ValueError("A freeze can be two months at most")
        return self


class FreezeOut(Schema):
    id: int
    name: str
    starts_at: datetime
    ends_at: datetime
    note: str | None


@router.get("/freezes", response_model=list[FreezeOut])
def list_freezes(db: DB, _: Staff, start: datetime | None = None, end: datetime | None = None) -> list[Freeze]:
    stmt = select(Freeze).order_by(Freeze.starts_at)
    if start and end:
        stmt = stmt.where(Freeze.starts_at < end, Freeze.ends_at > start)
    return list(db.scalars(stmt))


@router.post("/freezes", response_model=FreezeOut, status_code=201)
def create_freeze(body: FreezeIn, db: DB, actor: Admin) -> Freeze:
    f = Freeze(name=body.name.strip(), starts_at=body.starts_at, ends_at=body.ends_at, note=body.note)
    db.add(f)
    db.flush()
    audit.record(db, actor, "create", "freeze", f.id, f"Added change freeze {f.name}")
    db.commit()
    return f


@router.delete("/freezes/{freeze_id}", status_code=204)
def delete_freeze(freeze_id: int, db: DB, actor: Admin) -> None:
    f = db.get(Freeze, freeze_id)
    if f is None:
        raise not_found("That freeze")
    audit.record(db, actor, "delete", "freeze", f.id, f"Removed change freeze {f.name}")
    db.delete(f)
    db.commit()


# ======================================================================== impact


class ImpactNode(Schema):
    id: int
    name: str
    ci_type: str
    tag: str | None
    status: str
    criticality: str | None
    depth: int
    open_incidents: int


class ImpactEdge(Schema):
    source: int
    target: int
    kind: str


class ItemImpact(Schema):
    nodes: list[ImpactNode]
    edges: list[ImpactEdge]
    incidents: list[IncidentRow]
    changes: list[ChangeRow]


@router.get("/items/{ci_id}/impact", response_model=ItemImpact)
def item_impact(ci_id: int, db: DB, _: Staff, depth: int = 3) -> dict:
    """What this item relies on, what relies on it, and the open work around them."""
    if db.get(ConfigurationItem, ci_id) is None:
        raise not_found("That item")
    depth = max(1, min(depth, itil.MAX_DEPTH))
    g = itil.walk(db, [ci_id], "down", max_depth=depth)
    up = itil.walk(db, [ci_id], "up", max_depth=depth)
    for n, d in up.nodes.items():
        g.nodes.setdefault(n, d)
    g.edges |= up.edges
    ids = list(g.nodes)
    items = {c.id: c for c in db.scalars(select(ConfigurationItem).where(ConfigurationItem.id.in_(ids))).unique()}
    counts = dict(
        db.execute(
            select(Ticket.ci_id, func.count())
            .where(Ticket.ci_id.in_(ids), Ticket.status.in_(OPEN_STATUSES))
            .group_by(Ticket.ci_id)
        ).all()
    )
    nodes = [
        {
            "id": i,
            "name": items[i].name,
            "ci_type": items[i].ci_type,
            "tag": items[i].tag,
            "status": items[i].status,
            "criticality": items[i].criticality,
            "depth": d,
            "open_incidents": counts.get(i, 0),
        }
        for i, d in g.nodes.items()
        if i in items
    ]
    edges = [{"source": s, "target": t, "kind": k} for s, t, k in g.edges if s in g.nodes and t in g.nodes]
    down_ids = [i for i, d in g.nodes.items() if d >= 0]
    changes = (
        db.scalars(
            select(Change)
            .where(
                Change.status.in_(("awaiting_approval", "approved", "in_progress")),
                Change.id.in_(select(ChangeItem.change_id).where(ChangeItem.ci_id.in_(ids))),
            )
            .order_by(Change.planned_start)
        )
        .unique()
        .all()
    )
    return {
        "nodes": sorted(nodes, key=lambda n: (n["depth"], n["name"])),
        "edges": edges,
        "incidents": itil.open_incidents_on(db, down_ids),
        "changes": changes,
    }
