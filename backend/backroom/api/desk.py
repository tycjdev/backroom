"""Service desk API: tickets, their timeline, attachments, categories, catalogue and SLAs."""

import hashlib
from datetime import date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Response, UploadFile
from pydantic import Field, field_validator, model_validator
from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.orm import Session

from backroom.api.common import Page, Schema, paginate
from backroom.api.schemas_cmdb import CIRef, Ref
from backroom.api.schemas_core import UserRef
from backroom.auth import DB, STAFF, CurrentUser, Principal, require
from backroom.errors import Problem, conflict, not_found
from backroom.models import (
    Attachment,
    BusinessCalendar,
    CatalogueItem,
    Category,
    ConfigurationItem,
    Group,
    GroupMember,
    Holiday,
    KbArticle,
    SlaPolicy,
    Ticket,
    TicketArticle,
    TicketEvent,
    User,
)
from backroom.models.desk import OPEN_STATUSES, PRIORITIES, RESOLUTION_CODES, TICKET_STATUSES, TICKET_TYPES
from backroom.services import audit, automation, desk
from backroom.services.sla import DAYS, validate_hours

router = APIRouter(tags=["service desk"])
Staff = Annotated[Principal, Depends(require(*STAFF))]
Agent = Annotated[Principal, Depends(require("agent"))]
Admin = Annotated[Principal, Depends(require())]
MAX_ATTACHMENT = 10 * 1024 * 1024


# ---- schemas -----------------------------------------------------------------------------------


class GroupRef(Schema):
    id: int
    name: str


class ProblemBrief(Schema):
    number: int
    ref: str
    title: str
    status: str
    workaround: str | None


class TicketOut(Schema):
    id: int
    number: int
    ref: str
    ticket_type: str
    title: str
    description: str
    status: str
    impact: int
    urgency: int
    priority: str
    channel: str
    requester: UserRef
    assignee: UserRef | None
    group: GroupRef | None
    category: Ref | None
    ci: CIRef | None
    catalogue_item: Ref | None
    form_answers: dict[str, Any]
    merged_into_id: int | None
    problem_id: int | None
    problem: ProblemBrief | None
    response_due_at: datetime | None
    resolve_due_at: datetime | None
    first_response_at: datetime | None
    sla_paused_at: datetime | None
    response_breached: bool
    resolve_breached: bool
    resolved_at: datetime | None
    closed_at: datetime | None
    resolution_code: str | None
    resolution_note: str | None
    created_at: datetime
    updated_at: datetime


class TicketRow(Schema):
    id: int
    number: int
    ref: str
    ticket_type: str
    title: str
    status: str
    priority: str
    requester: UserRef
    assignee: UserRef | None
    group: GroupRef | None
    ci: CIRef | None
    resolve_due_at: datetime | None
    sla_paused_at: datetime | None
    resolve_breached: bool
    created_at: datetime
    updated_at: datetime


def _check(values: tuple[str, ...], label: str):
    def f(v):
        if v is not None and v not in values:
            raise ValueError(f"{label} must be one of: {', '.join(values)}")
        return v

    return f


class TicketCreate(Schema):
    ticket_type: str = "incident"
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=50000)
    impact: int = Field(default=3, ge=1, le=3)
    urgency: int = Field(default=3, ge=1, le=3)
    requester_id: int | None = None
    group_id: int | None = None
    assignee_id: int | None = None
    category_id: int | None = None
    ci_id: int | None = None
    _t = field_validator("ticket_type")(_check(TICKET_TYPES, "Type"))


class TicketUpdate(Schema):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=50000)
    ticket_type: str | None = None
    impact: int | None = Field(default=None, ge=1, le=3)
    urgency: int | None = Field(default=None, ge=1, le=3)
    group_id: int | None = None
    assignee_id: int | None = None
    category_id: int | None = None
    ci_id: int | None = None
    status: str | None = None
    resolution_code: str | None = None
    resolution_note: str | None = Field(default=None, max_length=20000)
    _s = field_validator("status")(_check(TICKET_STATUSES, "Status"))
    _r = field_validator("resolution_code")(_check(RESOLUTION_CODES, "Resolution"))
    _t = field_validator("ticket_type")(_check(TICKET_TYPES, "Type"))


class EventIn(Schema):
    body: str = Field(min_length=1, max_length=50000)
    public: bool = True
    status: str | None = None  # optional status change with the reply
    _s = field_validator("status")(_check(TICKET_STATUSES, "Status"))


class AttachmentOut(Schema):
    id: int
    filename: str
    content_type: str
    size: int
    event_id: int | None
    created_at: datetime


class EventOut(Schema):
    id: int
    kind: str
    author: UserRef | None
    body: str | None
    public: bool
    data: dict[str, Any]
    created_at: datetime
    attachments: list[AttachmentOut] = []


# ---- access helpers ----------------------------------------------------------------------------


def _is_staff(p: Principal) -> bool:
    return p.has("admin", *STAFF)


def get_ticket(db: Session, number: int, p: Principal, lock: bool = False) -> Ticket:
    stmt = select(Ticket).where(Ticket.number == number)
    if lock:
        stmt = stmt.with_for_update(of=Ticket)
    t = db.scalars(stmt).unique().first()
    if t is None or (not _is_staff(p) and t.requester_id != p.id):
        raise not_found("That ticket")
    return t


def _check_refs(db: Session, data: dict) -> None:
    for field_name, cls, label in (
        ("group_id", Group, "group"),
        ("category_id", Category, "category"),
        ("ci_id", ConfigurationItem, "item"),
    ):
        v = data.get(field_name)
        if v is not None and db.get(cls, v) is None:
            raise Problem(
                422,
                f"That {label} doesn't exist.",
                code="bad_reference",
                errors=[{"field": field_name, "message": f"Unknown {label}"}],
            )
    a = data.get("assignee_id")
    if a is not None:
        u = db.get(User, a)
        if u is None or not u.is_active or not u.has_role("admin", "agent"):
            raise Problem(
                422,
                "Tickets can only be assigned to active agents.",
                code="bad_assignee",
                errors=[{"field": "assignee_id", "message": "Not an agent"}],
            )
        g = data.get("group_id")
        if g is not None and not db.scalar(
            select(GroupMember.user_id).where(GroupMember.group_id == g, GroupMember.user_id == a)
        ):
            raise Problem(
                422,
                "That person isn't in the chosen group.",
                code="not_in_group",
                errors=[{"field": "assignee_id", "message": "Not in this group"}],
            )


# ---- tickets -----------------------------------------------------------------------------------

PRIORITY_ORDER = case({"p1": 1, "p2": 2, "p3": 3, "p4": 4}, value=Ticket.priority)


@router.get("/tickets", response_model=Page[TicketRow])
def list_tickets(
    db: DB,
    p: Staff,
    view: str = "open",
    q: str | None = None,
    ticket_type: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    group_id: int | None = None,
    assignee_id: int | None = None,
    requester_id: int | None = None,
    ci_id: int | None = None,
    sort: str = "priority",
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    stmt = select(Ticket)
    open_ = Ticket.status.in_(OPEN_STATUSES)
    my_groups = select(GroupMember.group_id).where(GroupMember.user_id == p.id)
    if view == "mine":
        stmt = stmt.where(open_, Ticket.assignee_id == p.id)
    elif view == "unassigned":
        stmt = stmt.where(
            open_, Ticket.assignee_id.is_(None), or_(Ticket.group_id.in_(my_groups), Ticket.group_id.is_(None))
        )
    elif view == "groups":
        stmt = stmt.where(open_, Ticket.group_id.in_(my_groups))
    elif view == "breaching":
        stmt = stmt.where(
            open_,
            Ticket.sla_paused_at.is_(None),
            or_(Ticket.resolve_breached.is_(True), Ticket.resolve_due_at <= desk.now() + timedelta(hours=4)),
        )
    elif view == "waiting":
        stmt = stmt.where(Ticket.status.in_(("waiting_on_requester", "waiting_on_vendor")))
    elif view == "resolved":
        stmt = stmt.where(Ticket.status.in_(("resolved", "closed")))
    elif view == "open":
        stmt = stmt.where(open_)
    elif view != "all":
        raise Problem(400, "Unknown view.", code="bad_view")
    if q:
        term = q.strip()
        num = term.upper().removeprefix("INC-").removeprefix("REQ-").removeprefix("#")
        conds = [Ticket.title.ilike(f"%{term}%"), Ticket.description.ilike(f"%{term}%")]
        if num.isdigit():
            conds.append(Ticket.number == int(num))
        stmt = stmt.where(or_(*conds))
    if ticket_type:
        stmt = stmt.where(Ticket.ticket_type == ticket_type)
    if status:
        stmt = stmt.where(Ticket.status.in_(status.split(",")))
    if priority:
        stmt = stmt.where(Ticket.priority.in_(priority.split(",")))
    for col, val in (
        (Ticket.group_id, group_id),
        (Ticket.assignee_id, assignee_id),
        (Ticket.requester_id, requester_id),
        (Ticket.ci_id, ci_id),
    ):
        if val:
            stmt = stmt.where(col == val)
    if sort == "due":
        stmt = stmt.order_by(Ticket.resolve_due_at.asc().nulls_last(), Ticket.number)
    elif sort == "updated":
        stmt = stmt.order_by(Ticket.updated_at.desc())
    elif sort == "newest":
        stmt = stmt.order_by(Ticket.number.desc())
    else:
        stmt = stmt.order_by(PRIORITY_ORDER, Ticket.resolve_due_at.asc().nulls_last(), Ticket.number)
    return paginate(db, stmt, limit, cursor, TicketRow)


@router.get("/tickets/counts")
def queue_counts(db: DB, p: Staff) -> dict:
    my_groups = select(GroupMember.group_id).where(GroupMember.user_id == p.id)
    open_ = Ticket.status.in_(OPEN_STATUSES)
    soon = desk.now() + timedelta(hours=4)

    def count(*conds) -> int:
        return db.scalar(select(func.count()).select_from(Ticket).where(*conds)) or 0

    return {
        "mine": count(open_, Ticket.assignee_id == p.id),
        "unassigned": count(
            open_, Ticket.assignee_id.is_(None), or_(Ticket.group_id.in_(my_groups), Ticket.group_id.is_(None))
        ),
        "groups": count(open_, Ticket.group_id.in_(my_groups)),
        "open": count(open_),
        "breaching": count(
            open_, Ticket.sla_paused_at.is_(None), or_(Ticket.resolve_breached.is_(True), Ticket.resolve_due_at <= soon)
        ),
        "waiting": count(Ticket.status.in_(("waiting_on_requester", "waiting_on_vendor"))),
    }


def _create(
    db: Session,
    p: Principal,
    body: TicketCreate,
    channel: str,
    *,
    catalogue: CatalogueItem | None = None,
    answers: dict | None = None,
) -> Ticket:
    agent = p.has("admin", "agent")
    data = body.model_dump()
    if not agent:
        # Employees raise tickets for themselves; IT decides routing and priority.
        for k in ("requester_id", "group_id", "assignee_id", "category_id"):
            data[k] = None
        if data.get("ci_id"):
            holds = db.scalar(
                select(ConfigurationItem.id).where(
                    ConfigurationItem.id == data["ci_id"], ConfigurationItem.owner_id == p.id
                )
            )
            if not holds:
                data["ci_id"] = None
    requester_id = data["requester_id"] or p.id
    req = db.get(User, requester_id)
    if req is None or not req.is_active:
        raise Problem(
            422,
            "That requester doesn't exist.",
            code="bad_reference",
            errors=[{"field": "requester_id", "message": "Unknown person"}],
        )
    _check_refs(db, data)
    group_id = data["group_id"]
    if group_id is None and data["category_id"]:
        cat = db.get(Category, data["category_id"])
        group_id = cat.default_group_id if cat else None
    if group_id is None and catalogue is not None:
        group_id = catalogue.group_id
    impact, urgency = data["impact"], data["urgency"]
    t = Ticket(
        ticket_type=data["ticket_type"],
        title=data["title"].strip(),
        description=data["description"] or "",
        impact=impact,
        urgency=urgency,
        priority=desk.priority_for(impact, urgency),
        channel=channel,
        requester_id=requester_id,
        created_by_id=p.id,
        group_id=group_id,
        assignee_id=data["assignee_id"],
        category_id=data["category_id"] or (catalogue.category_id if catalogue else None),
        ci_id=data["ci_id"],
        catalogue_item_id=catalogue.id if catalogue else None,
        form_answers=answers or {},
        status="open" if data["assignee_id"] else "new",
    )
    if catalogue is not None:
        t.priority = catalogue.priority
    db.add(t)
    db.flush()
    db.refresh(t)
    chosen = {k for k in ("group_id", "assignee_id", "category_id") if data[k]}
    ran = automation.apply_rules(db, t, locked=chosen)
    db.flush()
    db.refresh(t)
    desk.apply_sla(db, t)
    desk.add_event(db, t, "system", p.id, None, True, {"created": True, "via": channel})
    if ran:
        desk.add_event(db, t, "system", None, None, False, {"rules": ran})
    audit.record(db, p, "create", "ticket", t.number, f"Raised {t.ref}: {t.title}")
    desk.notify(db, desk.watchers(db, t), "new_ticket", f"New {t.ref}: {t.title}", req.name, desk.link(t), skip=p.id)
    if p.id != requester_id:
        desk.notify(
            db, {requester_id}, "raised_for_you", f"IT logged {t.ref} for you", t.title, f"/portal/tickets/{t.number}"
        )
    desk.email_requester(
        db,
        t,
        f"We've got it: {t.title}",
        f"Hi {req.name.split(' ')[0]},\n\nYour {'request' if t.ticket_type == 'request' else 'issue'} "
        f"is logged as {t.ref}. We'll update you here.",
    )
    if t.assignee_id and t.assignee_id != p.id:
        desk.notify(db, {t.assignee_id}, "assigned", f"{t.ref} is yours: {t.title}", None, desk.link(t))
    automation.emit(db, "ticket.created", automation.ticket_data(t))
    return t


@router.post("/tickets", response_model=TicketOut, status_code=201)
def create_ticket(body: TicketCreate, db: DB, p: CurrentUser) -> Ticket:
    t = _create(db, p, body, "agent" if p.has("admin", "agent") else ("api" if p.via == "api_key" else "portal"))
    db.commit()
    db.refresh(t)
    return t


@router.get("/tickets/{number}", response_model=TicketOut)
def read_ticket(number: int, db: DB, p: CurrentUser) -> Ticket:
    return get_ticket(db, number, p)


@router.patch("/tickets/{number}", response_model=TicketOut)
def update_ticket(number: int, body: TicketUpdate, db: DB, p: Agent) -> Ticket:
    t = get_ticket(db, number, p, lock=True)
    if t.status == "closed":
        raise conflict("Closed tickets can't change.", "closed")
    data = body.model_dump(exclude_unset=True)
    merged = {"group_id": data.get("group_id", t.group_id), "assignee_id": data.get("assignee_id", t.assignee_id)}
    if "group_id" in data and "assignee_id" not in data and t.assignee_id and data["group_id"] != t.group_id:
        # moving to another group drops an assignee who isn't in it
        in_group = data["group_id"] is not None and db.scalar(
            select(GroupMember.user_id).where(
                GroupMember.group_id == data["group_id"], GroupMember.user_id == t.assignee_id
            )
        )
        if not in_group:
            merged["assignee_id"] = None
            data["assignee_id"] = None
    _check_refs(db, {**data, **merged})
    before = audit.snapshot(
        t,
        [
            "title",
            "ticket_type",
            "impact",
            "urgency",
            "priority",
            "group_id",
            "assignee_id",
            "category_id",
            "ci_id",
            "status",
        ],
    )
    old_assignee, old_group, old_priority = t.assignee_id, t.group_id, t.priority
    for k in ("title", "description", "ticket_type", "impact", "urgency"):
        if data.get(k) is not None:
            setattr(t, k, data[k].strip() if k == "title" else data[k])
    for k in ("category_id", "ci_id"):
        if k in data:
            setattr(t, k, data[k])
    if "group_id" in data:
        t.group_id = data["group_id"]
    if "assignee_id" in data:
        t.assignee_id = data["assignee_id"]
    new_priority = desk.priority_for(t.impact, t.urgency)
    if ("impact" in data or "urgency" in data) and new_priority != t.priority:
        t.priority = new_priority
    if t.priority != old_priority or "ticket_type" in data:
        desk.apply_sla(db, t)
        desk.add_event(db, t, "priority", p.id, None, False, {"from": old_priority, "to": t.priority})
    if t.assignee_id != old_assignee or t.group_id != old_group:
        assignee = db.get(User, t.assignee_id) if t.assignee_id else None
        group = db.get(Group, t.group_id) if t.group_id else None
        desk.add_event(
            db,
            t,
            "assignment",
            p.id,
            None,
            False,
            {
                "assignee_id": t.assignee_id,
                "assignee": assignee.name if assignee else None,
                "group_id": t.group_id,
                "group": group.name if group else None,
            },
        )
        if t.assignee_id and t.assignee_id != old_assignee:
            desk.notify(db, {t.assignee_id}, "assigned", f"{t.ref} is yours: {t.title}", None, desk.link(t), skip=p.id)
            db.flush()
            db.refresh(t, ["assignee", "group"])
            automation.emit(db, "ticket.assigned", automation.ticket_data(t))
            if t.status == "new" and "status" not in data:
                desk.set_status(db, t, "open", p.id)
        elif t.group_id != old_group and t.assignee_id is None:
            desk.notify(
                db,
                desk.watchers(db, t),
                "new_ticket",
                f"{t.ref} moved to your group: {t.title}",
                None,
                desk.link(t),
                skip=p.id,
            )
    if "status" in data and data["status"] != t.status:
        desk.set_status(db, t, data["status"], p.id, data.get("resolution_code"), data.get("resolution_note"))
        if data["status"] == "resolved":
            note = f"\n\nWhat we did: {t.resolution_note}" if t.resolution_note else ""
            desk.email_requester(
                db,
                t,
                f"Resolved: {t.title}",
                f"We've marked {t.ref} as resolved.{note}\n\nIf it isn't fixed, reply and it reopens.",
            )
            desk.notify(
                db,
                {t.requester_id},
                "resolved",
                f"{t.ref} is resolved",
                t.title,
                f"/portal/tickets/{t.number}",
                skip=p.id,
            )
    db.flush()
    b, a = audit.diff(before, audit.snapshot(t, list(before)))
    if a:
        audit.record(db, p, "update", "ticket", t.number, f"Updated {t.ref}", b, a)
    db.commit()
    db.refresh(t)
    return t


@router.get("/tickets/{number}/events", response_model=list[EventOut])
def ticket_events(number: int, db: DB, p: CurrentUser) -> list[dict]:
    t = get_ticket(db, number, p)
    stmt = select(TicketEvent).where(TicketEvent.ticket_id == t.id).order_by(TicketEvent.id)
    if not _is_staff(p):
        stmt = stmt.where(TicketEvent.public.is_(True), TicketEvent.kind.in_(("reply", "status", "system")))
    events = db.scalars(stmt).unique().all()
    files: dict[int, list] = {}
    for a in db.scalars(select(Attachment).where(Attachment.ticket_id == t.id, Attachment.event_id.is_not(None))):
        files.setdefault(a.event_id, []).append(AttachmentOut.model_validate(a))
    return [
        {**EventOut.model_validate(e).model_dump(exclude={"attachments"}), "attachments": files.get(e.id, [])}
        for e in events
    ]


@router.post("/tickets/{number}/events", response_model=EventOut, status_code=201)
def add_reply(number: int, body: EventIn, db: DB, p: CurrentUser) -> dict:
    t = get_ticket(db, number, p, lock=True)
    agent = p.has("admin", "agent")
    is_requester = t.requester_id == p.id
    if not agent and not is_requester:
        raise Problem(403, "Your role can only read this ticket.", code="forbidden")
    if not agent and not body.public:
        raise Problem(403, "Only IT can add internal notes.", code="forbidden")
    if t.status == "closed":
        raise conflict("This ticket is closed. Raise a new one if you still need help.", "closed")
    if body.status and not agent:
        raise Problem(403, "Only IT can change the status.", code="forbidden")
    ev = desk.add_event(db, t, "reply" if body.public else "note", p.id, body.body.strip(), body.public)
    if body.public and agent and not is_requester:
        desk.mark_first_response(t, p.user)
        desk.email_requester(db, t, f"Update on {t.title}", f"{p.user.name} wrote:\n\n{body.body.strip()}")
        desk.notify(
            db,
            {t.requester_id},
            "reply",
            f"{p.user.name} replied on {t.ref}",
            body.body[:200],
            f"/portal/tickets/{t.number}",
        )
        if t.status == "new" and not body.status:
            desk.set_status(db, t, "open", p.id)
    if is_requester and body.public:
        if t.status in ("waiting_on_requester", "resolved"):
            desk.set_status(db, t, "open", p.id)
        desk.notify(
            db,
            desk.watchers(db, t),
            "reply",
            f"{t.ref}: {p.user.name} replied",
            body.body[:200],
            desk.link(t),
            skip=p.id,
        )
    if body.status:
        desk.set_status(
            db,
            t,
            body.status,
            p.id,
            "fixed" if body.status == "resolved" else None,
            body.body.strip() if body.status == "resolved" else None,
        )
    db.commit()
    db.refresh(ev)
    return {**EventOut.model_validate(ev).model_dump(exclude={"attachments"}), "attachments": []}


class MergeIn(Schema):
    into: int


@router.post("/tickets/{number}/merge", response_model=TicketOut)
def merge_ticket(number: int, body: MergeIn, db: DB, p: Agent) -> Ticket:
    if number == body.into:
        raise Problem(422, "A ticket can't merge into itself.", code="self_merge")
    src = get_ticket(db, number, p, lock=True)
    dst = get_ticket(db, body.into, p, lock=True)
    if dst.status == "closed":
        raise conflict(f"{dst.ref} is closed.", "closed")
    desk.add_event(db, dst, "system", p.id, None, False, {"merged_from": src.ref, "title": src.title})
    if src.description:
        desk.add_event(db, dst, "note", p.id, f"From {src.ref} ({src.requester.name}):\n\n{src.description}", False)
    src.merged_into_id = dst.id
    desk.set_status(db, src, "closed", p.id, "duplicate", f"Merged into {dst.ref}")
    desk.add_event(db, src, "system", p.id, None, True, {"merged_into": dst.ref})
    audit.record(db, p, "merge", "ticket", src.number, f"Merged {src.ref} into {dst.ref}")
    db.commit()
    db.refresh(dst)
    return dst


# ---- attachments -------------------------------------------------------------------------------


@router.post("/tickets/{number}/attachments", response_model=AttachmentOut, status_code=201)
async def upload_attachment(
    number: int, db: DB, p: CurrentUser, file: Annotated[UploadFile, File()], event_id: int | None = None
) -> Attachment:
    t = get_ticket(db, number, p)
    if not p.has("admin", "agent") and t.requester_id != p.id:
        raise Problem(403, "Your role can only read this ticket.", code="forbidden")
    data = await file.read(MAX_ATTACHMENT + 1)
    if len(data) > MAX_ATTACHMENT:
        raise Problem(413, "Files can be up to 10 MB.", code="too_large")
    if not data:
        raise Problem(422, "That file is empty.", code="empty_file")
    if event_id is not None:
        ev = db.get(TicketEvent, event_id)
        if ev is None or ev.ticket_id != t.id or ev.author_id != p.id:
            raise Problem(422, "That message isn't yours to attach to.", code="bad_reference")
    name = "".join("_" if ch in '/\\"\r\n;' else ch for ch in (file.filename or "file"))[:255] or "file"
    a = Attachment(
        ticket_id=t.id,
        event_id=event_id,
        filename=name,
        content_type=(file.content_type or "application/octet-stream")[:120],
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        data=data,
        uploaded_by=p.id,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


@router.get("/attachments/{att_id}")
def download_attachment(att_id: int, db: DB, p: CurrentUser) -> Response:
    a = db.get(Attachment, att_id)
    if a is None:
        raise not_found("That file")
    t = db.get(Ticket, a.ticket_id)
    if t is None or (not _is_staff(p) and t.requester_id != p.id):
        raise not_found("That file")
    if a.event_id is not None and not _is_staff(p):
        ev = db.get(TicketEvent, a.event_id)
        if ev is not None and not ev.public:
            raise not_found("That file")
    safe_inline = a.content_type in (
        "image/png",
        "image/jpeg",
        "image/gif",
        "image/webp",
        "application/pdf",
        "text/plain",
    )
    disposition = "inline" if safe_inline else "attachment"
    return Response(
        a.data,
        media_type=a.content_type if safe_inline else "application/octet-stream",
        headers={
            "content-disposition": f'{disposition}; filename="{a.filename}"',
            "content-security-policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'",
        },
    )


@router.get("/tickets/{number}/attachments", response_model=list[AttachmentOut])
def list_attachments(number: int, db: DB, p: CurrentUser) -> list[Attachment]:
    t = get_ticket(db, number, p)
    return list(db.scalars(select(Attachment).where(Attachment.ticket_id == t.id).order_by(Attachment.id)))


# ---- knowledge links ---------------------------------------------------------------------------


class ArticleLink(Schema):
    article_id: int


@router.get("/tickets/{number}/articles", response_model=list[Ref])
def ticket_articles(number: int, db: DB, p: CurrentUser) -> list[dict]:
    t = get_ticket(db, number, p)
    rows = db.scalars(
        select(KbArticle)
        .join(TicketArticle, TicketArticle.article_id == KbArticle.id)
        .where(TicketArticle.ticket_id == t.id)
    ).unique()
    return [{"id": a.id, "name": a.title} for a in rows if _is_staff(p) or (a.status == "published" and not a.internal)]


@router.post("/tickets/{number}/articles", status_code=204)
def link_article(number: int, body: ArticleLink, db: DB, p: Agent) -> None:
    t = get_ticket(db, number, p)
    if db.get(KbArticle, body.article_id) is None:
        raise not_found("That article")
    if not db.get(TicketArticle, (t.id, body.article_id)):
        db.add(TicketArticle(ticket_id=t.id, article_id=body.article_id))
        db.commit()


# ---- requester's own tickets -------------------------------------------------------------------


@router.get("/me/tickets", response_model=Page[TicketRow])
def my_tickets(db: DB, p: CurrentUser, state: str = "open", limit: int = 50, cursor: str | None = None) -> dict:
    stmt = select(Ticket).where(Ticket.requester_id == p.id)
    if state == "open":
        stmt = stmt.where(Ticket.status.in_(OPEN_STATUSES + ("resolved",)))
    elif state == "closed":
        stmt = stmt.where(Ticket.status == "closed")
    return paginate(db, stmt.order_by(Ticket.updated_at.desc()), limit, cursor, TicketRow)


# ---- categories --------------------------------------------------------------------------------


class CategoryIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    default_group_id: int | None = None
    active: bool = True


class CategoryOut(Schema):
    id: int
    name: str
    default_group_id: int | None
    active: bool


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: DB, _: CurrentUser) -> list[Category]:
    return list(db.scalars(select(Category).order_by(Category.name)))


@router.post("/categories", response_model=CategoryOut, status_code=201)
def create_category(body: CategoryIn, db: DB, p: Admin) -> Category:
    if db.scalar(select(Category.id).where(func.lower(Category.name) == body.name.strip().lower())):
        raise conflict("A category with that name exists.", "name_taken")
    if body.default_group_id and db.get(Group, body.default_group_id) is None:
        raise Problem(422, "That group doesn't exist.", code="bad_reference")
    c = Category(name=body.name.strip(), default_group_id=body.default_group_id, active=body.active)
    db.add(c)
    db.flush()
    audit.record(db, p, "create", "category", c.id, f"Added category {c.name}")
    db.commit()
    return c


@router.patch("/categories/{cat_id}", response_model=CategoryOut)
def update_category(cat_id: int, body: CategoryIn, db: DB, p: Admin) -> Category:
    c = db.get(Category, cat_id)
    if c is None:
        raise not_found("That category")
    if db.scalar(
        select(Category.id).where(func.lower(Category.name) == body.name.strip().lower(), Category.id != c.id)
    ):
        raise conflict("A category with that name exists.", "name_taken")
    if body.default_group_id and db.get(Group, body.default_group_id) is None:
        raise Problem(422, "That group doesn't exist.", code="bad_reference")
    before = audit.snapshot(c)
    c.name, c.default_group_id, c.active = body.name.strip(), body.default_group_id, body.active
    db.flush()
    b, a = audit.diff(before, audit.snapshot(c))
    if a:
        audit.record(db, p, "update", "category", c.id, f"Updated category {c.name}", b, a)
    db.commit()
    return c


# ---- catalogue ---------------------------------------------------------------------------------

FIELD_TYPES = ("text", "textarea", "date", "select", "checkbox", "number", "person")


class FormField(Schema):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    label: str = Field(min_length=1, max_length=120)
    type: str
    required: bool = False
    options: list[str] = []
    help: str | None = Field(default=None, max_length=300)
    _t = field_validator("type")(_check(FIELD_TYPES, "Field type"))

    @model_validator(mode="after")
    def _opts(self):
        if self.type == "select" and not self.options:
            raise ValueError(f"{self.label}: a choice field needs options")
        return self


class CatalogueIn(Schema):
    name: str = Field(min_length=1, max_length=160)
    summary: str | None = Field(default=None, max_length=300)
    icon: str | None = Field(default=None, max_length=40)
    category_id: int | None = None
    group_id: int | None = None
    form: list[FormField] = []
    priority: str = "p4"
    active: bool = True
    sort: int = 100
    _p = field_validator("priority")(_check(PRIORITIES, "Priority"))

    @field_validator("form")
    @classmethod
    def _unique_keys(cls, v: list[FormField]) -> list[FormField]:
        keys = [f.key for f in v]
        if len(keys) != len(set(keys)):
            raise ValueError("Each field needs its own key")
        return v


class CatalogueOut(Schema):
    id: int
    name: str
    summary: str | None
    icon: str | None
    category_id: int | None
    group_id: int | None
    form: list[dict[str, Any]]
    priority: str
    active: bool
    sort: int


@router.get("/catalogue", response_model=list[CatalogueOut])
def list_catalogue(db: DB, p: CurrentUser, include_inactive: bool = False) -> list[CatalogueItem]:
    stmt = select(CatalogueItem).order_by(CatalogueItem.sort, CatalogueItem.name)
    if not (include_inactive and p.has("admin")):
        stmt = stmt.where(CatalogueItem.active.is_(True))
    return list(db.scalars(stmt))


def _save_catalogue(db: Session, item: CatalogueItem, body: CatalogueIn) -> None:
    if body.group_id and db.get(Group, body.group_id) is None:
        raise Problem(422, "That group doesn't exist.", code="bad_reference")
    if body.category_id and db.get(Category, body.category_id) is None:
        raise Problem(422, "That category doesn't exist.", code="bad_reference")
    item.name, item.summary, item.icon = body.name.strip(), body.summary, body.icon
    item.category_id, item.group_id, item.priority = body.category_id, body.group_id, body.priority
    item.form = [f.model_dump() for f in body.form]
    item.active, item.sort = body.active, body.sort


@router.post("/catalogue", response_model=CatalogueOut, status_code=201)
def create_catalogue(body: CatalogueIn, db: DB, p: Admin) -> CatalogueItem:
    if db.scalar(select(CatalogueItem.id).where(func.lower(CatalogueItem.name) == body.name.strip().lower())):
        raise conflict("A catalogue item with that name exists.", "name_taken")
    item = CatalogueItem(name="")
    _save_catalogue(db, item, body)
    db.add(item)
    db.flush()
    audit.record(db, p, "create", "catalogue", item.id, f"Added catalogue item {item.name}")
    db.commit()
    return item


@router.put("/catalogue/{item_id}", response_model=CatalogueOut)
def update_catalogue(item_id: int, body: CatalogueIn, db: DB, p: Admin) -> CatalogueItem:
    item = db.get(CatalogueItem, item_id)
    if item is None:
        raise not_found("That catalogue item")
    if db.scalar(
        select(CatalogueItem.id).where(
            func.lower(CatalogueItem.name) == body.name.strip().lower(), CatalogueItem.id != item.id
        )
    ):
        raise conflict("A catalogue item with that name exists.", "name_taken")
    before = audit.snapshot(item)
    _save_catalogue(db, item, body)
    db.flush()
    b, a = audit.diff(before, audit.snapshot(item))
    if a:
        audit.record(db, p, "update", "catalogue", item.id, f"Updated catalogue item {item.name}", b, a)
    db.commit()
    return item


class RequestIn(Schema):
    answers: dict[str, Any] = {}
    details: str = Field(default="", max_length=20000)
    requester_id: int | None = None


def _validate_answers(form: list[dict], answers: dict) -> dict:
    clean: dict[str, Any] = {}
    errors = []
    for f in form:
        v = answers.get(f["key"])
        empty = v is None or v == "" or v == []
        if empty:
            if f.get("required") and f["type"] != "checkbox":
                errors.append({"field": f"answers.{f['key']}", "message": f"{f['label']} is required"})
            continue
        t = f["type"]
        if t == "select" and v not in f.get("options", []):
            errors.append({"field": f"answers.{f['key']}", "message": "Choose one of the options"})
        elif t == "date":
            try:
                date.fromisoformat(str(v))
            except ValueError:
                errors.append({"field": f"answers.{f['key']}", "message": "Use a date"})
        elif t == "number":
            try:
                v = float(v)
            except (TypeError, ValueError):
                errors.append({"field": f"answers.{f['key']}", "message": "Use a number"})
        elif t == "checkbox":
            v = bool(v)
        else:
            v = str(v)[:5000]
        clean[f["key"]] = v
    if errors:
        raise Problem(422, "Some fields need attention.", code="validation", errors=errors)
    return clean


@router.post("/catalogue/{item_id}/request", response_model=TicketOut, status_code=201)
def request_item(item_id: int, body: RequestIn, db: DB, p: CurrentUser) -> Ticket:
    item = db.get(CatalogueItem, item_id)
    if item is None or not item.active:
        raise not_found("That catalogue item")
    answers = _validate_answers(item.form, body.answers)
    lines = []
    for f in item.form:
        if f["key"] in answers:
            v = answers[f["key"]]
            if f["type"] == "person":
                u = db.get(User, int(v)) if str(v).isdigit() else None
                v = u.name if u else v
            lines.append(f"{f['label']}: {'Yes' if v is True else 'No' if v is False else v}")
    description = "\n".join(lines) + (f"\n\n{body.details.strip()}" if body.details.strip() else "")
    who = db.get(User, body.requester_id) if body.requester_id and p.has("admin", "agent") else p.user
    title = f"{item.name}" + (f" for {who.name}" if who and who.id != p.id else "")
    create = TicketCreate(
        ticket_type="request", title=title[:200], description=description, requester_id=who.id if who else None
    )
    t = _create(db, p, create, "portal" if not p.has("admin", "agent") else "agent", catalogue=item, answers=answers)
    db.commit()
    db.refresh(t)
    return t


# ---- SLA settings ------------------------------------------------------------------------------


class PolicyOut(Schema):
    id: int
    ticket_type: str
    priority: str
    response_minutes: int
    resolve_minutes: int
    calendar_id: int | None


class PolicyIn(Schema):
    id: int
    response_minutes: int = Field(ge=1, le=60 * 24 * 90)
    resolve_minutes: int = Field(ge=1, le=60 * 24 * 365)
    business_hours: bool = True

    @model_validator(mode="after")
    def _order(self):
        if self.resolve_minutes < self.response_minutes:
            raise ValueError("Resolve time can't be shorter than response time")
        return self


@router.get("/sla-policies", response_model=list[PolicyOut])
def list_policies(db: DB, _: Staff) -> list[SlaPolicy]:
    return list(db.scalars(select(SlaPolicy).order_by(SlaPolicy.ticket_type, SlaPolicy.priority)))


@router.put("/sla-policies", response_model=list[PolicyOut])
def save_policies(body: list[PolicyIn], db: DB, p: Admin) -> list[SlaPolicy]:
    cal = db.scalars(select(BusinessCalendar).order_by(BusinessCalendar.id)).first()
    for item in body:
        pol = db.get(SlaPolicy, item.id)
        if pol is None:
            raise not_found("That SLA policy")
        before = audit.snapshot(pol)
        pol.response_minutes, pol.resolve_minutes = item.response_minutes, item.resolve_minutes
        pol.calendar_id = cal.id if item.business_hours and cal else None
        db.flush()
        b, a = audit.diff(before, audit.snapshot(pol))
        if a:
            audit.record(
                db, p, "update", "sla_policy", pol.id, f"Changed {pol.ticket_type} {pol.priority.upper()} targets", b, a
            )
    db.commit()
    return list(db.scalars(select(SlaPolicy).order_by(SlaPolicy.ticket_type, SlaPolicy.priority)))


class HolidayOut(Schema):
    id: int
    day: date
    name: str


class CalendarOut(Schema):
    id: int
    name: str
    timezone: str
    hours: dict[str, list[list[str]]]
    holidays: list[HolidayOut] = []


class CalendarIn(Schema):
    hours: dict[str, list[list[str]]]

    @field_validator("hours")
    @classmethod
    def _hours(cls, v):
        msg = validate_hours(v)
        if msg:
            raise ValueError(msg)
        return {d: v.get(d, []) for d in DAYS}


class HolidayIn(Schema):
    day: date
    name: str = Field(min_length=1, max_length=120)


@router.get("/calendar", response_model=CalendarOut)
def read_calendar(db: DB, _: Staff) -> dict:
    cal = db.scalars(select(BusinessCalendar).order_by(BusinessCalendar.id)).first()
    if cal is None:
        raise not_found("The business calendar")
    hols = db.scalars(select(Holiday).where(Holiday.calendar_id == cal.id).order_by(Holiday.day))
    return {
        **CalendarOut.model_validate(cal).model_dump(exclude={"holidays"}),
        "holidays": [HolidayOut.model_validate(h) for h in hols],
    }


@router.put("/calendar", response_model=CalendarOut)
def save_calendar(body: CalendarIn, db: DB, p: Admin) -> dict:
    cal = db.scalars(select(BusinessCalendar).order_by(BusinessCalendar.id)).first()
    if cal is None:
        raise not_found("The business calendar")
    if not any(body.hours.values()):
        raise Problem(422, "Business hours need at least one working day.", code="no_hours")
    before = {"hours": cal.hours}
    cal.hours = body.hours
    audit.record(db, p, "update", "calendar", cal.id, "Changed business hours", before, {"hours": body.hours})
    db.commit()
    return read_calendar(db, p)


@router.post("/calendar/holidays", response_model=HolidayOut, status_code=201)
def add_holiday(body: HolidayIn, db: DB, p: Admin) -> Holiday:
    cal = db.scalars(select(BusinessCalendar).order_by(BusinessCalendar.id)).first()
    if cal is None:
        raise not_found("The business calendar")
    if db.scalar(select(Holiday.id).where(Holiday.calendar_id == cal.id, Holiday.day == body.day)):
        raise conflict("That day is already a holiday.", "exists")
    h = Holiday(calendar_id=cal.id, day=body.day, name=body.name.strip())
    db.add(h)
    audit.record(db, p, "create", "holiday", None, f"Added holiday {h.name} on {h.day.isoformat()}")
    db.commit()
    return h


@router.delete("/calendar/holidays/{holiday_id}", status_code=204)
def remove_holiday(holiday_id: int, db: DB, p: Admin) -> None:
    h = db.get(Holiday, holiday_id)
    if h is None:
        raise not_found("That holiday")
    audit.record(db, p, "delete", "holiday", None, f"Removed holiday {h.name} on {h.day.isoformat()}")
    db.execute(delete(Holiday).where(Holiday.id == h.id))
    db.commit()
