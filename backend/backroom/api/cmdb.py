"""CMDB, assets, licences and alerts."""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from backroom.api.common import Page, paginate
from backroom.api.schemas_cmdb import (
    AlertOut,
    AlertUpdate,
    AssignmentOut,
    CheckinIn,
    CheckoutIn,
    CICreate,
    CIOut,
    CIRef,
    CIUpdate,
    LicenceIn,
    LicenceOut,
    LocationIn,
    LocationOut,
    ModelIn,
    ModelOut,
    ProductIn,
    ProductOut,
    RelationshipIn,
    RelationshipOut,
    SeatIn,
    SeatOut,
    VendorIn,
    VendorOut,
)
from backroom.auth import DB, STAFF, CurrentUser, Principal, require
from backroom.errors import Problem, conflict, not_found
from backroom.models import (
    Alert,
    Assignment,
    ConfigurationItem,
    Licence,
    LicenceSeat,
    Location,
    Model,
    Product,
    Relationship,
    User,
    Vendor,
)
from backroom.models.cmdb import HARDWARE_TYPES, SERVICE_TYPES
from backroom.services import audit
from backroom.services.cmdb import annual_cost, check_refs, default_refresh_due, seats_used, unique_tag_serial

router = APIRouter(tags=["cmdb"])
Staff = Annotated[Principal, Depends(require(*STAFF))]
Agent = Annotated[Principal, Depends(require("agent"))]

# ---- lookups -----------------------------------------------------------------------------------


def _name_taken(db: Session, cls, name: str, except_id: int | None = None, **extra) -> bool:
    stmt = select(cls.id).where(func.lower(cls.name) == name.lower())
    for k, v in extra.items():
        stmt = stmt.where(func.lower(getattr(cls, k)) == v.lower())
    if except_id is not None:
        stmt = stmt.where(cls.id != except_id)
    return db.scalar(stmt) is not None


def _counts(db: Session, col) -> dict[int, int]:
    return dict(db.execute(select(col, func.count()).where(col.is_not(None)).group_by(col)).all())


@router.get("/locations", response_model=list[LocationOut])
def list_locations(db: DB, _: CurrentUser) -> list[dict]:
    counts = _counts(db, ConfigurationItem.location_id)
    return [
        {**LocationOut.model_validate(loc).model_dump(), "items": counts.get(loc.id, 0)}
        for loc in db.scalars(select(Location).order_by(Location.name))
    ]


@router.post("/locations", response_model=LocationOut, status_code=201)
def create_location(body: LocationIn, db: DB, p: Agent) -> Location:
    if _name_taken(db, Location, body.name.strip()):
        raise conflict("A location with that name exists.", "name_taken")
    loc = Location(**{**body.model_dump(), "name": body.name.strip()})
    db.add(loc)
    db.flush()
    audit.record(db, p, "create", "location", loc.id, f"Added location {loc.name}", None, audit.snapshot(loc))
    db.commit()
    return loc


@router.patch("/locations/{loc_id}", response_model=LocationOut)
def update_location(loc_id: int, body: LocationIn, db: DB, p: Agent) -> Location:
    loc = db.get(Location, loc_id) or _raise(not_found("That location"))
    if _name_taken(db, Location, body.name.strip(), loc.id):
        raise conflict("A location with that name exists.", "name_taken")
    before = audit.snapshot(loc)
    for k, v in body.model_dump().items():
        setattr(loc, k, v.strip() if k == "name" else v)
    db.flush()
    b, a = audit.diff(before, audit.snapshot(loc))
    if a:
        audit.record(db, p, "update", "location", loc.id, f"Updated location {loc.name}", b, a)
    db.commit()
    return loc


@router.get("/vendors", response_model=list[VendorOut])
def list_vendors(db: DB, _: Staff) -> list[Vendor]:
    return list(db.scalars(select(Vendor).order_by(Vendor.name)))


@router.post("/vendors", response_model=VendorOut, status_code=201)
def create_vendor(body: VendorIn, db: DB, p: Agent) -> Vendor:
    if _name_taken(db, Vendor, body.name.strip()):
        raise conflict("A vendor with that name exists.", "name_taken")
    v = Vendor(**{**body.model_dump(), "name": body.name.strip()})
    db.add(v)
    db.flush()
    audit.record(db, p, "create", "vendor", v.id, f"Added vendor {v.name}", None, audit.snapshot(v))
    db.commit()
    return v


@router.patch("/vendors/{vendor_id}", response_model=VendorOut)
def update_vendor(vendor_id: int, body: VendorIn, db: DB, p: Agent) -> Vendor:
    v = db.get(Vendor, vendor_id) or _raise(not_found("That vendor"))
    if _name_taken(db, Vendor, body.name.strip(), v.id):
        raise conflict("A vendor with that name exists.", "name_taken")
    before = audit.snapshot(v)
    for k, val in body.model_dump().items():
        setattr(v, k, val.strip() if k == "name" else val)
    db.flush()
    b, a = audit.diff(before, audit.snapshot(v))
    if a:
        audit.record(db, p, "update", "vendor", v.id, f"Updated vendor {v.name}", b, a)
    db.commit()
    return v


@router.get("/models", response_model=list[ModelOut])
def list_models(db: DB, _: Staff) -> list[dict]:
    counts = _counts(db, ConfigurationItem.model_id)
    return [
        {**ModelOut.model_validate(m).model_dump(), "items": counts.get(m.id, 0)}
        for m in db.scalars(select(Model).order_by(Model.manufacturer, Model.name))
    ]


@router.post("/models", response_model=ModelOut, status_code=201)
def create_model(body: ModelIn, db: DB, p: Agent) -> Model:
    if _name_taken(db, Model, body.name.strip(), manufacturer=body.manufacturer.strip()):
        raise conflict("That model already exists.", "name_taken")
    m = Model(**{**body.model_dump(), "name": body.name.strip(), "manufacturer": body.manufacturer.strip()})
    db.add(m)
    db.flush()
    audit.record(db, p, "create", "model", m.id, f"Added model {m.manufacturer} {m.name}", None, audit.snapshot(m))
    db.commit()
    return m


@router.patch("/models/{model_id}", response_model=ModelOut)
def update_model(model_id: int, body: ModelIn, db: DB, p: Agent) -> Model:
    m = db.get(Model, model_id) or _raise(not_found("That model"))
    if _name_taken(db, Model, body.name.strip(), m.id, manufacturer=body.manufacturer.strip()):
        raise conflict("That model already exists.", "name_taken")
    in_use = db.scalar(select(func.count()).select_from(ConfigurationItem).where(ConfigurationItem.model_id == m.id))
    if in_use and body.ci_type != m.ci_type:
        raise conflict("Items use this model, so its type can't change.", "in_use")
    before = audit.snapshot(m)
    for k, v in body.model_dump().items():
        setattr(m, k, v.strip() if isinstance(v, str) and k in ("name", "manufacturer") else v)
    db.flush()
    b, a = audit.diff(before, audit.snapshot(m))
    if a:
        audit.record(db, p, "update", "model", m.id, f"Updated model {m.manufacturer} {m.name}", b, a)
    db.commit()
    return m


@router.get("/products", response_model=list[ProductOut])
def list_products(db: DB, _: Staff) -> list[Product]:
    return list(db.scalars(select(Product).order_by(Product.publisher, Product.name)))


@router.post("/products", response_model=ProductOut, status_code=201)
def create_product(body: ProductIn, db: DB, p: Agent) -> Product:
    if _name_taken(db, Product, body.name.strip(), publisher=body.publisher.strip()):
        raise conflict("That product already exists.", "name_taken")
    prod = Product(
        publisher=body.publisher.strip(),
        name=body.name.strip(),
        match_pattern=(body.match_pattern or "").strip().lower() or None,
    )
    db.add(prod)
    db.flush()
    audit.record(db, p, "create", "product", prod.id, f"Added product {prod.publisher} {prod.name}")
    db.commit()
    return prod


@router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(product_id: int, body: ProductIn, db: DB, p: Agent) -> Product:
    prod = db.get(Product, product_id) or _raise(not_found("That product"))
    if _name_taken(db, Product, body.name.strip(), prod.id, publisher=body.publisher.strip()):
        raise conflict("That product already exists.", "name_taken")
    before = audit.snapshot(prod)
    prod.publisher, prod.name = body.publisher.strip(), body.name.strip()
    prod.match_pattern = (body.match_pattern or "").strip().lower() or None
    db.flush()
    b, a = audit.diff(before, audit.snapshot(prod))
    if a:
        audit.record(db, p, "update", "product", prod.id, f"Updated product {prod.publisher} {prod.name}", b, a)
    db.commit()
    return prod


def _raise(exc: Exception):
    raise exc


# ---- configuration items -----------------------------------------------------------------------


def _ci_query(
    q: str | None,
    ci_type: str | None,
    kind: str | None,
    status: str | None,
    location_id: int | None,
    owner_id: int | None,
    department_id: int | None,
    model_id: int | None,
    warranty_before: date | None,
    refresh_before: date | None,
    include_retired: bool,
) -> Select:
    stmt = select(ConfigurationItem)
    if q:
        like = f"%{q.strip()}%"
        stmt = (
            stmt.outerjoin(Model, Model.id == ConfigurationItem.model_id)
            .outerjoin(User, User.id == ConfigurationItem.owner_id)
            .where(
                or_(
                    ConfigurationItem.name.ilike(like),
                    ConfigurationItem.tag.ilike(like),
                    ConfigurationItem.serial.ilike(like),
                    ConfigurationItem.hostname.ilike(like),
                    Model.name.ilike(like),
                    User.name.ilike(like),
                )
            )
        )
    if ci_type:
        stmt = stmt.where(ConfigurationItem.ci_type.in_(ci_type.split(",")))
    if kind == "hardware":
        stmt = stmt.where(ConfigurationItem.ci_type.in_(HARDWARE_TYPES))
    elif kind == "service":
        stmt = stmt.where(ConfigurationItem.ci_type.in_(SERVICE_TYPES))
    if status:
        stmt = stmt.where(ConfigurationItem.status.in_(status.split(",")))
    elif not include_retired:
        stmt = stmt.where(ConfigurationItem.status.not_in(("retired", "disposed")))
    if location_id:
        stmt = stmt.where(ConfigurationItem.location_id == location_id)
    if owner_id:
        stmt = stmt.where(ConfigurationItem.owner_id == owner_id)
    if department_id:
        stmt = stmt.where(ConfigurationItem.department_id == department_id)
    if model_id:
        stmt = stmt.where(ConfigurationItem.model_id == model_id)
    if warranty_before:
        stmt = stmt.where(ConfigurationItem.warranty_end <= warranty_before)
    if refresh_before:
        stmt = stmt.where(ConfigurationItem.refresh_due <= refresh_before)
    return stmt


SORTS = {
    "name": (ConfigurationItem.name,),
    "tag": (ConfigurationItem.tag,),
    "warranty_end": (ConfigurationItem.warranty_end,),
    "refresh_due": (ConfigurationItem.refresh_due,),
    "purchase_date": (ConfigurationItem.purchase_date,),
    "updated": (ConfigurationItem.updated_at.desc(),),
}


@router.get("/items", response_model=Page[CIOut])
def list_items(
    db: DB,
    _: Staff,
    q: str | None = None,
    ci_type: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    location_id: int | None = None,
    owner_id: int | None = None,
    department_id: int | None = None,
    model_id: int | None = None,
    warranty_before: date | None = None,
    refresh_before: date | None = None,
    include_retired: bool = False,
    sort: str = "name",
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    stmt = _ci_query(
        q,
        ci_type,
        kind,
        status,
        location_id,
        owner_id,
        department_id,
        model_id,
        warranty_before,
        refresh_before,
        include_retired,
    )
    order = SORTS.get(sort.lstrip("-"), SORTS["name"])
    if sort.startswith("-"):
        order = tuple(o.desc() if hasattr(o, "desc") else o for o in order)
    stmt = stmt.order_by(*(o.nulls_last() if hasattr(o, "nulls_last") else o for o in order), ConfigurationItem.id)
    return paginate(db, stmt, limit, cursor, CIOut)


def _get_ci(db: Session, ci_id: int, lock: bool = False) -> ConfigurationItem:
    stmt = select(ConfigurationItem).where(ConfigurationItem.id == ci_id)
    if lock:
        stmt = stmt.with_for_update(of=ConfigurationItem)
    ci = db.scalars(stmt).unique().first()
    if ci is None:
        raise not_found("That item")
    return ci


@router.post("/items", response_model=CIOut, status_code=201)
def create_item(body: CICreate, db: DB, p: Agent) -> ConfigurationItem:
    data = body.model_dump(exclude_unset=True)
    check_refs(db, data)
    unique_tag_serial(db, body.tag, body.serial)
    if body.ci_type in SERVICE_TYPES and (body.model_id or body.tag or body.serial):
        raise Problem(422, "Applications and services don't take a model, tag or serial.", code="bad_fields")
    if body.model_id:
        model = db.get(Model, body.model_id)
        assert model is not None
        if model.ci_type != body.ci_type:
            raise Problem(
                422,
                "That model is a different kind of device.",
                code="bad_reference",
                errors=[{"field": "model_id", "message": "Model type doesn't match"}],
            )
    name = (body.name or "").strip()
    if not name:
        model = db.get(Model, body.model_id) if body.model_id else None
        name = f"{model.manufacturer} {model.name}" if model else (body.tag or "")
    default_status = "in_use" if body.ci_type in SERVICE_TYPES else "in_stock"
    ci = ConfigurationItem(
        **{k: v for k, v in data.items() if k not in ("name", "attributes")},
        name=name,
        attributes=body.attributes or {},
    )
    if ci.status is None:
        ci.status = default_status
    db.add(ci)
    db.flush()
    db.refresh(ci)
    if ci.refresh_due is None and "refresh_due" not in data:
        ci.refresh_due = default_refresh_due(ci)
    db.flush()
    audit.record(db, p, "create", "ci", ci.id, f"Added {ci.name}", None, audit.snapshot(ci))
    db.commit()
    db.refresh(ci)
    return ci


@router.get("/items/{ci_id}", response_model=CIOut)
def get_item(ci_id: int, db: DB, p: CurrentUser) -> ConfigurationItem:
    ci = _get_ci(db, ci_id)
    if not p.has(*STAFF):
        holds = db.scalar(
            select(Assignment.id).where(
                Assignment.ci_id == ci.id, Assignment.user_id == p.id, Assignment.returned_at.is_(None)
            )
        )
        if not holds:
            raise Problem(403, "You can only see devices assigned to you.", code="forbidden")
    return ci


@router.patch("/items/{ci_id}", response_model=CIOut)
def update_item(ci_id: int, body: CIUpdate, db: DB, p: Agent) -> ConfigurationItem:
    ci = _get_ci(db, ci_id, lock=True)
    data = body.model_dump(exclude_unset=True)
    check_refs(db, data)
    unique_tag_serial(db, data.get("tag"), data.get("serial"), ci.id)
    if "model_id" in data and data["model_id"]:
        model = db.get(Model, data["model_id"])
        assert model is not None
        if model.ci_type != ci.ci_type:
            raise Problem(
                422,
                "That model is a different kind of device.",
                code="bad_reference",
                errors=[{"field": "model_id", "message": "Model type doesn't match"}],
            )
    if data.get("status") == "in_use" and ci.is_hardware:
        has_holder = db.scalar(select(Assignment.id).where(Assignment.ci_id == ci.id, Assignment.returned_at.is_(None)))
        if not has_holder:
            raise conflict("Check the device out to set it in use.", "use_checkout")
    if data.get("status") in ("retired", "disposed", "in_stock"):
        open_a = db.scalar(select(Assignment).where(Assignment.ci_id == ci.id, Assignment.returned_at.is_(None)))
        if open_a is not None:
            raise conflict("Check the device in before changing its status.", "checked_out")
    before = audit.snapshot(ci)
    for k, v in data.items():
        if k == "name":
            if v and v.strip():
                ci.name = v.strip()
        elif k == "attributes":
            ci.attributes = v or {}
        else:
            setattr(ci, k, v)
    if data.get("status") in ("retired", "disposed") and ci.retired_at is None:
        ci.retired_at = datetime.now(UTC)
    elif data.get("status") and data["status"] not in ("retired", "disposed"):
        ci.retired_at = None
    db.flush()
    db.refresh(ci)
    if ("purchase_date" in data or "model_id" in data) and "refresh_due" not in data:
        ci.refresh_due = default_refresh_due(ci)
    db.flush()
    b, a = audit.diff(before, audit.snapshot(ci))
    if a:
        audit.record(db, p, "update", "ci", ci.id, f"Updated {ci.name}", b, a)
    db.commit()
    db.refresh(ci)
    return ci


@router.post("/items/{ci_id}/checkout", response_model=AssignmentOut, status_code=201)
def checkout(ci_id: int, body: CheckoutIn, db: DB, p: Agent) -> Assignment:
    ci = _get_ci(db, ci_id, lock=True)
    if not ci.is_hardware:
        raise conflict("Only devices can be checked out.", "not_hardware")
    if ci.status in ("retired", "disposed"):
        raise conflict(f"{ci.name} is {ci.status} and can't be checked out.", "retired")
    if db.scalar(select(Assignment.id).where(Assignment.ci_id == ci.id, Assignment.returned_at.is_(None))):
        raise conflict(f"{ci.name} is already checked out. Check it in first.", "checked_out")
    user = None
    if body.user_id is not None:
        user = db.get(User, body.user_id)
        if user is None or not user.is_active:
            raise Problem(
                422,
                "That person doesn't exist or is deactivated.",
                code="bad_reference",
                errors=[{"field": "user_id", "message": "Unknown person"}],
            )
    if body.location_id is not None and db.get(Location, body.location_id) is None:
        raise Problem(
            422,
            "That location doesn't exist.",
            code="bad_reference",
            errors=[{"field": "location_id", "message": "Unknown location"}],
        )
    a = Assignment(
        ci_id=ci.id,
        user_id=body.user_id,
        location_id=body.location_id,
        checked_out_by=p.id,
        expected_return=body.expected_return,
        note=body.note,
    )
    db.add(a)
    before = audit.snapshot(ci, ["status", "owner_id", "location_id", "department_id"])
    ci.status = "in_use"
    ci.owner_id = body.user_id
    if body.location_id:
        ci.location_id = body.location_id
    if user is not None and user.department_id:
        ci.department_id = user.department_id
    db.flush()
    who = user.name if user else db.get(Location, body.location_id).name  # type: ignore[union-attr]
    b, after = audit.diff(before, audit.snapshot(ci, ["status", "owner_id", "location_id", "department_id"]))
    audit.record(db, p, "checkout", "ci", ci.id, f"Checked out {ci.name} to {who}", b, after)
    db.commit()
    db.refresh(a)
    return a


@router.post("/items/{ci_id}/checkin", response_model=AssignmentOut)
def checkin(ci_id: int, body: CheckinIn, db: DB, p: Agent) -> Assignment:
    ci = _get_ci(db, ci_id, lock=True)
    a = db.scalars(select(Assignment).where(Assignment.ci_id == ci.id, Assignment.returned_at.is_(None))).first()
    if a is None:
        raise conflict(f"{ci.name} isn't checked out.", "not_checked_out")
    if body.location_id is not None and db.get(Location, body.location_id) is None:
        raise Problem(422, "That location doesn't exist.", code="bad_reference")
    before = audit.snapshot(ci, ["status", "owner_id", "location_id"])
    a.returned_at = datetime.now(UTC)
    a.returned_by = p.id
    a.return_note = body.note
    ci.status = body.status
    ci.owner_id = None
    if body.location_id:
        ci.location_id = body.location_id
    if body.status == "retired":
        ci.retired_at = datetime.now(UTC)
    db.flush()
    b, after = audit.diff(before, audit.snapshot(ci, ["status", "owner_id", "location_id"]))
    holder = a.user.name if a.user else (a.location.name if a.location else "a location")
    audit.record(db, p, "checkin", "ci", ci.id, f"Checked in {ci.name} from {holder}", b, after)
    db.commit()
    db.refresh(a)
    return a


@router.post("/assignments/{assignment_id}/acknowledge", response_model=AssignmentOut)
def acknowledge(assignment_id: int, db: DB, p: CurrentUser) -> Assignment:
    a = db.get(Assignment, assignment_id)
    if a is None or a.user_id != p.id:
        raise not_found("That assignment")
    if a.returned_at is not None:
        raise conflict("That device was already returned.", "returned")
    if a.acknowledged_at is None:
        a.acknowledged_at = datetime.now(UTC)
        ci = db.get(ConfigurationItem, a.ci_id)
        audit.record(
            db,
            p,
            "acknowledge",
            "ci",
            a.ci_id,
            f"{p.user.name} confirmed they received {ci.name if ci else 'a device'}",
        )
        db.commit()
    return a


@router.get("/items/{ci_id}/assignments", response_model=list[AssignmentOut])
def item_assignments(ci_id: int, db: DB, _: Staff) -> list[Assignment]:
    _get_ci(db, ci_id)
    return list(
        db.scalars(
            select(Assignment).where(Assignment.ci_id == ci_id).order_by(Assignment.checked_out_at.desc())
        ).unique()
    )


@router.get("/items/{ci_id}/relationships", response_model=list[RelationshipOut])
def item_relationships(ci_id: int, db: DB, _: Staff) -> list[dict]:
    _get_ci(db, ci_id)
    rels = db.scalars(
        select(Relationship).where(or_(Relationship.source_id == ci_id, Relationship.target_id == ci_id))
    ).all()
    ids = {r.target_id if r.source_id == ci_id else r.source_id for r in rels}
    others = (
        {c.id: c for c in db.scalars(select(ConfigurationItem).where(ConfigurationItem.id.in_(ids))).unique()}
        if ids
        else {}
    )
    out = []
    for r in rels:
        outgoing = r.source_id == ci_id
        other = others[r.target_id if outgoing else r.source_id]
        out.append(
            {"id": r.id, "kind": r.kind, "direction": "out" if outgoing else "in", "other": CIRef.model_validate(other)}
        )
    out.sort(key=lambda x: (x["direction"], x["kind"], x["other"].name.lower()))
    return out


def _would_cycle(db: Session, source_id: int, target_id: int) -> bool:
    """depends_on and runs_on must not form a loop: walk from target and see if we reach source."""
    seen, frontier = {target_id}, [target_id]
    while frontier:
        nxt = db.scalars(
            select(Relationship.target_id).where(
                Relationship.source_id.in_(frontier), Relationship.kind.in_(("depends_on", "runs_on"))
            )
        ).all()
        frontier = [n for n in nxt if n not in seen]
        if source_id in frontier:
            return True
        seen.update(frontier)
    return False


@router.post("/items/{ci_id}/relationships", response_model=RelationshipOut, status_code=201)
def add_relationship(ci_id: int, body: RelationshipIn, db: DB, p: Agent) -> dict:
    src = _get_ci(db, ci_id)
    dst = _get_ci(db, body.target_id)
    if src.id == dst.id:
        raise Problem(422, "An item can't relate to itself.", code="self_link")
    if db.scalar(
        select(Relationship.id).where(
            Relationship.source_id == src.id, Relationship.target_id == dst.id, Relationship.kind == body.kind
        )
    ):
        raise conflict("That link already exists.", "exists")
    if body.kind in ("depends_on", "runs_on") and _would_cycle(db, src.id, dst.id):
        raise conflict(f"That would make a loop: {dst.name} already depends on {src.name}.", "cycle")
    r = Relationship(source_id=src.id, target_id=dst.id, kind=body.kind)
    db.add(r)
    db.flush()
    label = body.kind.replace("_", " ")
    audit.record(
        db,
        p,
        "link",
        "ci",
        src.id,
        f"Linked {src.name} {label} {dst.name}",
        None,
        {"kind": body.kind, "target_id": dst.id},
    )
    db.commit()
    return {"id": r.id, "kind": r.kind, "direction": "out", "other": CIRef.model_validate(dst)}


@router.delete("/relationships/{rel_id}", status_code=204)
def remove_relationship(rel_id: int, db: DB, p: Agent) -> None:
    r = db.get(Relationship, rel_id)
    if r is None:
        raise not_found("That link")
    src, dst = db.get(ConfigurationItem, r.source_id), db.get(ConfigurationItem, r.target_id)
    audit.record(
        db,
        p,
        "unlink",
        "ci",
        r.source_id,
        f"Unlinked {src.name if src else '?'} {r.kind.replace('_', ' ')} {dst.name if dst else '?'}",
        {"kind": r.kind, "target_id": r.target_id},
        None,
    )
    db.delete(r)
    db.commit()


@router.get("/items/{ci_id}/seats", response_model=list[dict])
def item_seats(ci_id: int, db: DB, _: Staff) -> list[dict]:
    _get_ci(db, ci_id)
    seats = db.scalars(
        select(LicenceSeat).where(LicenceSeat.ci_id == ci_id, LicenceSeat.released_at.is_(None))
    ).unique()
    out = []
    for s in seats:
        lic = db.get(Licence, s.licence_id)
        out.append(
            {
                "seat_id": s.id,
                "licence_id": s.licence_id,
                "licence": lic.name if lic else "",
                "assigned_at": s.assigned_at,
            }
        )
    return out


# ---- licences ----------------------------------------------------------------------------------


def _licence_out(db: Session, lic: Licence, used: int | None = None) -> dict:
    data = LicenceOut.model_validate(lic).model_dump()
    data["seats_used"] = seats_used(db, lic.id) if used is None else used
    data["annual_cost"] = annual_cost(lic)
    return data


@router.get("/licences", response_model=list[LicenceOut])
def list_licences(db: DB, _: Staff, q: str | None = None, include_cancelled: bool = False) -> list[dict]:
    stmt = select(Licence).join(Product, Product.id == Licence.product_id).order_by(Product.name, Licence.name)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Licence.name.ilike(like), Product.name.ilike(like), Product.publisher.ilike(like)))
    if not include_cancelled:
        stmt = stmt.where(Licence.cancelled_at.is_(None))
    lics = db.scalars(stmt).unique().all()
    used = dict(
        db.execute(
            select(LicenceSeat.licence_id, func.count())
            .where(LicenceSeat.released_at.is_(None))
            .group_by(LicenceSeat.licence_id)
        ).all()
    )
    return [_licence_out(db, lic, used.get(lic.id, 0)) for lic in lics]


def _check_licence_refs(db: Session, body: LicenceIn) -> None:
    if db.get(Product, body.product_id) is None:
        raise Problem(
            422,
            "That product doesn't exist.",
            code="bad_reference",
            errors=[{"field": "product_id", "message": "Unknown product"}],
        )
    check_refs(db, {"vendor_id": body.vendor_id, "owner_id": body.owner_id, "department_id": body.department_id})


@router.post("/licences", response_model=LicenceOut, status_code=201)
def create_licence(body: LicenceIn, db: DB, p: Agent) -> dict:
    _check_licence_refs(db, body)
    lic = Licence(**body.model_dump())
    db.add(lic)
    db.flush()
    db.refresh(lic)
    audit.record(db, p, "create", "licence", lic.id, f"Added licence {lic.name}", None, audit.snapshot(lic))
    db.commit()
    return _licence_out(db, lic)


def _get_licence(db: Session, lic_id: int, lock: bool = False) -> Licence:
    stmt = select(Licence).where(Licence.id == lic_id)
    if lock:
        stmt = stmt.with_for_update(of=Licence)
    lic = db.scalars(stmt).unique().first()
    if lic is None:
        raise not_found("That licence")
    return lic


@router.get("/licences/{lic_id}", response_model=LicenceOut)
def get_licence(lic_id: int, db: DB, _: Staff) -> dict:
    return _licence_out(db, _get_licence(db, lic_id))


@router.put("/licences/{lic_id}", response_model=LicenceOut)
def update_licence(lic_id: int, body: LicenceIn, db: DB, p: Agent) -> dict:
    lic = _get_licence(db, lic_id, lock=True)
    _check_licence_refs(db, body)
    used = seats_used(db, lic.id)
    if body.seats_total is not None and body.seats_total < used:
        raise conflict(
            f"{used} seats are in use. Take some back before lowering the total to {body.seats_total}.", "seats_in_use"
        )
    if body.licence_type != lic.licence_type and used:
        raise conflict("Take back every seat before changing the licence type.", "seats_in_use")
    before = audit.snapshot(lic)
    for k, v in body.model_dump().items():
        setattr(lic, k, v)
    db.flush()
    b, a = audit.diff(before, audit.snapshot(lic))
    if a:
        audit.record(db, p, "update", "licence", lic.id, f"Updated licence {lic.name}", b, a)
    db.commit()
    db.refresh(lic)
    return _licence_out(db, lic)


@router.post("/licences/{lic_id}/cancel", response_model=LicenceOut)
def cancel_licence(lic_id: int, db: DB, p: Agent) -> dict:
    lic = _get_licence(db, lic_id, lock=True)
    if lic.cancelled_at is None:
        now = datetime.now(UTC)
        lic.cancelled_at = now
        for s in db.scalars(
            select(LicenceSeat).where(LicenceSeat.licence_id == lic.id, LicenceSeat.released_at.is_(None))
        ):
            s.released_at = now
        audit.record(db, p, "cancel", "licence", lic.id, f"Cancelled licence {lic.name} and took back its seats")
        db.commit()
    return _licence_out(db, lic)


@router.get("/licences/{lic_id}/seats", response_model=list[SeatOut])
def list_seats(lic_id: int, db: DB, _: Staff, include_released: bool = False) -> list[LicenceSeat]:
    _get_licence(db, lic_id)
    stmt = select(LicenceSeat).where(LicenceSeat.licence_id == lic_id).order_by(LicenceSeat.assigned_at.desc())
    if not include_released:
        stmt = stmt.where(LicenceSeat.released_at.is_(None))
    return list(db.scalars(stmt).unique())


@router.post("/licences/{lic_id}/seats", response_model=SeatOut, status_code=201)
def give_seat(lic_id: int, body: SeatIn, db: DB, p: Agent) -> LicenceSeat:
    # Lock the licence row: two people can't hand out the last seat at the same time.
    lic = _get_licence(db, lic_id, lock=True)
    if lic.cancelled_at is not None:
        raise conflict("That licence is cancelled.", "cancelled")
    if lic.licence_type == "per_user" and body.user_id is None:
        raise Problem(422, "This licence is per person. Choose a person.", code="wrong_holder")
    if lic.licence_type == "per_device" and body.ci_id is None:
        raise Problem(422, "This licence is per device. Choose a device.", code="wrong_holder")
    holder_name = ""
    if body.user_id is not None:
        user = db.get(User, body.user_id)
        if user is None or not user.is_active:
            raise Problem(422, "That person doesn't exist or is deactivated.", code="bad_reference")
        holder_name = user.name
        dup = LicenceSeat.user_id == body.user_id
    else:
        ci = db.get(ConfigurationItem, body.ci_id)
        if ci is None or not ci.is_hardware:
            raise Problem(422, "That device doesn't exist.", code="bad_reference")
        holder_name = ci.name
        dup = LicenceSeat.ci_id == body.ci_id
    if db.scalar(
        select(LicenceSeat.id).where(LicenceSeat.licence_id == lic.id, dup, LicenceSeat.released_at.is_(None))
    ):
        raise conflict(f"{holder_name} already has a seat.", "has_seat")
    used = seats_used(db, lic.id)
    if lic.seats_total is not None and used >= lic.seats_total:
        raise conflict(f"All {lic.seats_total} seats are in use. Take one back or buy more first.", "no_seats")
    seat = LicenceSeat(licence_id=lic.id, user_id=body.user_id, ci_id=body.ci_id, assigned_by=p.id)
    db.add(seat)
    db.flush()
    audit.record(
        db,
        p,
        "give_seat",
        "licence",
        lic.id,
        f"Gave a {lic.name} seat to {holder_name}",
        None,
        {"seats_used": used + 1},
    )
    db.commit()
    db.refresh(seat)
    return seat


@router.delete("/licences/{lic_id}/seats/{seat_id}", status_code=204)
def release_seat(lic_id: int, seat_id: int, db: DB, p: Agent) -> None:
    lic = _get_licence(db, lic_id, lock=True)
    seat = db.get(LicenceSeat, seat_id)
    if seat is None or seat.licence_id != lic.id:
        raise not_found("That seat")
    if seat.released_at is None:
        seat.released_at = datetime.now(UTC)
        holder = seat.user.name if seat.user else (seat.ci.name if seat.ci else "?")
        audit.record(db, p, "release_seat", "licence", lic.id, f"Took back a {lic.name} seat from {holder}")
        db.commit()


# ---- alerts ------------------------------------------------------------------------------------


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(db: DB, _: Staff, status: str = "open") -> list[dict]:
    stmt = select(Alert).order_by(Alert.due_date.nulls_first(), Alert.id)
    if status == "open":
        from backroom.api.system import org_today

        today = org_today(db)
        stmt = stmt.where(or_(Alert.status == "open", and_(Alert.status == "snoozed", Alert.snoozed_until <= today)))
    elif status != "all":
        stmt = stmt.where(Alert.status == status)
    out = []
    for a in db.scalars(stmt).unique():
        d = AlertOut.model_validate(a).model_dump()
        d["licence"] = {"id": a.licence.id, "name": a.licence.name} if a.licence else None
        out.append(d)
    return out


@router.patch("/alerts/{alert_id}", response_model=AlertOut)
def update_alert(alert_id: int, body: AlertUpdate, db: DB, p: Agent) -> dict:
    a = db.get(Alert, alert_id)
    if a is None:
        raise not_found("That alert")
    if body.action == "snooze":
        a.status = "snoozed"
        a.snoozed_until = datetime.now(UTC).date() + timedelta(days=body.snooze_days or 7)
    elif body.action == "close":
        a.status, a.closed_at, a.closed_by, a.closed_reason = "done", datetime.now(UTC), p.id, "manual"
    else:
        a.status, a.snoozed_until, a.closed_at, a.closed_reason = "open", None, None, None
    audit.record(db, p, body.action, "alert", a.id, f"{body.action.capitalize()}d alert: {a.message}")
    db.commit()
    db.refresh(a)
    d = AlertOut.model_validate(a).model_dump()
    d["licence"] = {"id": a.licence.id, "name": a.licence.name} if a.licence else None
    return d


# ---- my devices --------------------------------------------------------------------------------


@router.get("/me/devices")
def my_devices(db: DB, p: CurrentUser) -> dict:
    assignments = (
        db.scalars(
            select(Assignment)
            .where(Assignment.user_id == p.id, Assignment.returned_at.is_(None))
            .order_by(Assignment.checked_out_at.desc())
        )
        .unique()
        .all()
    )
    items = (
        {
            c.id: c
            for c in db.scalars(
                select(ConfigurationItem).where(ConfigurationItem.id.in_([a.ci_id for a in assignments]))
            ).unique()
        }
        if assignments
        else {}
    )
    seats = (
        db.scalars(select(LicenceSeat).where(LicenceSeat.user_id == p.id, LicenceSeat.released_at.is_(None)))
        .unique()
        .all()
    )
    lics = (
        {
            lic.id: lic
            for lic in db.scalars(select(Licence).where(Licence.id.in_([s.licence_id for s in seats]))).unique()
        }
        if seats
        else {}
    )
    return {
        "devices": [
            {
                "assignment": AssignmentOut.model_validate(a).model_dump(),
                "item": CIOut.model_validate(items[a.ci_id]).model_dump(),
            }
            for a in assignments
        ],
        "licences": [
            {
                "seat_id": s.id,
                "assigned_at": s.assigned_at,
                "licence": lics[s.licence_id].name,
                "product": lics[s.licence_id].product.name,
                "publisher": lics[s.licence_id].product.publisher,
            }
            for s in seats
        ],
    }
