"""Users, groups and departments."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import delete, func, or_, select

from backroom.api.common import Page, Schema, paginate
from backroom.api.schemas_core import DepartmentRef, UserCreate, UserOut, UserRef, UserUpdate
from backroom.auth import DB, STAFF, CurrentUser, Principal, require
from backroom.errors import Problem, conflict, not_found
from backroom.models import Department, Group, GroupMember, User, UserSession
from backroom.security import hash_password, password_problem
from backroom.services import audit

router = APIRouter(tags=["people"])
Admin = Annotated[Principal, Depends(require())]
Staff = Annotated[Principal, Depends(require(*STAFF))]


def _email_taken(db, email: str, except_id: int | None = None) -> bool:
    stmt = select(User.id).where(func.lower(User.email) == email.lower())
    if except_id is not None:
        stmt = stmt.where(User.id != except_id)
    return db.scalar(stmt) is not None


def _check_department(db, dept_id: int | None) -> None:
    if dept_id is not None and db.get(Department, dept_id) is None:
        raise Problem(
            422,
            "That department doesn't exist.",
            code="bad_reference",
            errors=[{"field": "department_id", "message": "Unknown department"}],
        )


@router.get("/users", response_model=Page[UserOut])
def list_users(
    db: DB,
    _: Staff,
    q: str | None = None,
    role: str | None = None,
    active: bool | None = True,
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    stmt = select(User).order_by(User.name, User.id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.name.ilike(like), User.email.ilike(like)))
    if role:
        stmt = stmt.where(User.roles.contains([role]))
    if active is not None:
        stmt = stmt.where(User.is_active.is_(active))
    return paginate(db, stmt, limit, cursor, UserOut)


@router.get("/people/search", response_model=list[UserRef])
def search_people(db: DB, _: CurrentUser, q: str = Query(min_length=1, max_length=100)) -> list[User]:
    """Lightweight lookup any signed-in person can use, e.g. to name who a request is for."""
    like = f"%{q.strip()}%"
    stmt = (
        select(User)
        .where(User.is_active.is_(True), or_(User.name.ilike(like), User.email.ilike(like)))
        .order_by(User.name)
        .limit(10)
    )
    return list(db.scalars(stmt).unique())


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, db: DB, p: Admin) -> User:
    if _email_taken(db, body.email):
        raise conflict("Someone already uses that email.", "email_taken")
    _check_department(db, body.department_id)
    if body.password is not None and (msg := password_problem(body.password)):
        raise Problem(422, msg, code="weak_password", errors=[{"field": "password", "message": msg}])
    user = User(
        email=body.email.lower(),
        name=body.name.strip(),
        title=body.title,
        phone=body.phone,
        roles=body.roles or ["employee"],
        department_id=body.department_id,
        password_hash=hash_password(body.password) if body.password else None,
    )
    db.add(user)
    db.flush()
    audit.record(db, p, "create", "user", user.id, f"Added {user.name}", None, audit.snapshot(user))
    db.commit()
    db.refresh(user)
    return user


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: int, db: DB, p: CurrentUser) -> User:
    if user_id != p.id and not p.has(*STAFF):
        raise Problem(403, "Your role can't see other people's profiles.", code="forbidden")
    user = db.get(User, user_id)
    if user is None:
        raise not_found("That person")
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdate, db: DB, p: Admin) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise not_found("That person")
    before = audit.snapshot(user)
    data = body.model_dump(exclude_unset=True)
    if "email" in data and data["email"] is not None:
        if _email_taken(db, data["email"], user.id):
            raise conflict("Someone already uses that email.", "email_taken")
        user.email = data["email"].lower()
    if "department_id" in data:
        _check_department(db, data["department_id"])
        user.department_id = data["department_id"]
    for field in ("name", "title", "phone"):
        if field in data and (field != "name" or data[field]):
            setattr(user, field, data[field])
    if data.get("roles") is not None:
        if user.id == p.id and "admin" not in data["roles"]:
            raise conflict("You can't remove your own admin role. Ask another admin.", "self_demote")
        user.roles = data["roles"]
    if data.get("is_active") is not None:
        if user.id == p.id and not data["is_active"]:
            raise conflict("You can't deactivate yourself.", "self_deactivate")
        user.is_active = data["is_active"]
        if not user.is_active:
            db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    if data.get("password"):
        if msg := password_problem(data["password"]):
            raise Problem(422, msg, code="weak_password", errors=[{"field": "password", "message": msg}])
        user.password_hash = hash_password(data["password"])
    _guard_last_admin(db, user)
    db.flush()
    b, a = audit.diff(before, audit.snapshot(user))
    if data.get("password"):
        a["password"] = "reset"
    if a:
        audit.record(db, p, "update", "user", user.id, f"Updated {user.name}", b, a)
    db.commit()
    db.refresh(user)
    return user


def _guard_last_admin(db, changed: User) -> None:
    db.flush()
    admins = db.scalar(
        select(func.count()).select_from(User).where(User.is_active.is_(True), User.roles.contains(["admin"]))
    )
    if not admins:
        raise conflict("Backroom needs at least one active admin.", "last_admin")


# ---- departments -------------------------------------------------------------------------------


class DepartmentIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    cost_centre: str | None = Field(default=None, max_length=40)


class DepartmentOut(DepartmentRef):
    cost_centre: str | None
    people: int = 0


@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(db: DB, _: CurrentUser) -> list[dict]:
    counts = dict(
        db.execute(
            select(User.department_id, func.count()).where(User.is_active.is_(True)).group_by(User.department_id)
        ).all()
    )
    return [
        {"id": d.id, "name": d.name, "cost_centre": d.cost_centre, "people": counts.get(d.id, 0)}
        for d in db.scalars(select(Department).order_by(Department.name))
    ]


@router.post("/departments", response_model=DepartmentOut, status_code=201)
def create_department(body: DepartmentIn, db: DB, p: Admin) -> dict:
    name = body.name.strip()
    if db.scalar(select(Department.id).where(func.lower(Department.name) == name.lower())):
        raise conflict("A department with that name exists.", "name_taken")
    d = Department(name=name, cost_centre=body.cost_centre)
    db.add(d)
    db.flush()
    audit.record(db, p, "create", "department", d.id, f"Added department {d.name}", None, audit.snapshot(d))
    db.commit()
    return {"id": d.id, "name": d.name, "cost_centre": d.cost_centre, "people": 0}


@router.patch("/departments/{dept_id}", response_model=DepartmentOut)
def update_department(dept_id: int, body: DepartmentIn, db: DB, p: Admin) -> dict:
    d = db.get(Department, dept_id)
    if d is None:
        raise not_found("That department")
    name = body.name.strip()
    if db.scalar(select(Department.id).where(func.lower(Department.name) == name.lower(), Department.id != d.id)):
        raise conflict("A department with that name exists.", "name_taken")
    before = audit.snapshot(d)
    d.name, d.cost_centre = name, body.cost_centre
    db.flush()
    b, a = audit.diff(before, audit.snapshot(d))
    if a:
        audit.record(db, p, "update", "department", d.id, f"Updated department {d.name}", b, a)
    db.commit()
    people = db.scalar(select(func.count()).select_from(User).where(User.department_id == d.id)) or 0
    return {"id": d.id, "name": d.name, "cost_centre": d.cost_centre, "people": people}


@router.delete("/departments/{dept_id}", status_code=204)
def delete_department(dept_id: int, db: DB, p: Admin) -> None:
    d = db.get(Department, dept_id)
    if d is None:
        raise not_found("That department")
    if db.scalar(select(func.count()).select_from(User).where(User.department_id == d.id)):
        raise conflict("Move its people to another department first.", "in_use")
    audit.record(db, p, "delete", "department", d.id, f"Removed department {d.name}", audit.snapshot(d))
    db.delete(d)
    db.commit()


# ---- groups ------------------------------------------------------------------------------------


class GroupIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    email: str | None = Field(default=None, max_length=254)
    member_ids: list[int] | None = None


class GroupOut(Schema):
    id: int
    name: str
    description: str | None
    email: str | None
    members: list[UserRef]


def _group_out(db, g: Group) -> dict:
    members = (
        db.scalars(
            select(User)
            .join(GroupMember, GroupMember.user_id == User.id)
            .where(GroupMember.group_id == g.id)
            .order_by(User.name)
        )
        .unique()
        .all()
    )
    return {"id": g.id, "name": g.name, "description": g.description, "email": g.email, "members": members}


def _set_members(db, g: Group, ids: list[int]) -> None:
    ids = sorted(set(ids))
    found = set(db.scalars(select(User.id).where(User.id.in_(ids), User.is_active.is_(True))))
    missing = [i for i in ids if i not in found]
    if missing:
        raise Problem(
            422,
            "Some members don't exist or are deactivated.",
            code="bad_reference",
            errors=[{"field": "member_ids", "message": f"Unknown: {missing}"}],
        )
    db.execute(delete(GroupMember).where(GroupMember.group_id == g.id))
    for uid in ids:
        db.add(GroupMember(group_id=g.id, user_id=uid))


@router.get("/groups", response_model=list[GroupOut])
def list_groups(db: DB, _: Staff) -> list[dict]:
    return [_group_out(db, g) for g in db.scalars(select(Group).order_by(Group.name))]


@router.post("/groups", response_model=GroupOut, status_code=201)
def create_group(body: GroupIn, db: DB, p: Admin) -> dict:
    name = body.name.strip()
    if db.scalar(select(Group.id).where(func.lower(Group.name) == name.lower())):
        raise conflict("A group with that name exists.", "name_taken")
    g = Group(name=name, description=body.description, email=body.email)
    db.add(g)
    db.flush()
    if body.member_ids:
        _set_members(db, g, body.member_ids)
    audit.record(
        db,
        p,
        "create",
        "group",
        g.id,
        f"Added group {g.name}",
        None,
        {**audit.snapshot(g), "member_ids": sorted(set(body.member_ids or []))},
    )
    db.commit()
    return _group_out(db, g)


@router.patch("/groups/{group_id}", response_model=GroupOut)
def update_group(group_id: int, body: GroupIn, db: DB, p: Admin) -> dict:
    g = db.get(Group, group_id)
    if g is None:
        raise not_found("That group")
    name = body.name.strip()
    if db.scalar(select(Group.id).where(func.lower(Group.name) == name.lower(), Group.id != g.id)):
        raise conflict("A group with that name exists.", "name_taken")
    old_members = sorted(db.scalars(select(GroupMember.user_id).where(GroupMember.group_id == g.id)))
    before = {**audit.snapshot(g), "member_ids": old_members}
    g.name, g.description, g.email = name, body.description, body.email
    if body.member_ids is not None:
        _set_members(db, g, body.member_ids)
    db.flush()
    new_members = sorted(db.scalars(select(GroupMember.user_id).where(GroupMember.group_id == g.id)))
    b, a = audit.diff(before, {**audit.snapshot(g), "member_ids": new_members})
    if a:
        audit.record(db, p, "update", "group", g.id, f"Updated group {g.name}", b, a)
    db.commit()
    return _group_out(db, g)


@router.delete("/groups/{group_id}", status_code=204)
def delete_group(group_id: int, db: DB, p: Admin) -> None:
    g = db.get(Group, group_id)
    if g is None:
        raise not_found("That group")
    audit.record(db, p, "delete", "group", g.id, f"Removed group {g.name}", audit.snapshot(g))
    db.delete(g)
    db.commit()
