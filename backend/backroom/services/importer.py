"""CSV import for devices. Reads Backroom's own columns and a Snipe-IT asset export."""

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backroom.models import Assignment, ConfigurationItem, Department, Location, Model, User, Vendor
from backroom.models.cmdb import HARDWARE_TYPES
from backroom.services import audit
from backroom.services.cmdb import add_months, default_refresh_due

MAX_ROWS = 5000

# Header aliases, lower-cased. The first name in each list is Backroom's own column.
ALIASES: dict[str, list[str]] = {
    "tag": ["tag", "asset tag", "asset_tag", "asset id"],
    "name": ["name", "asset name", "device name"],
    "serial": ["serial", "serial number", "serial no", "serial_number"],
    "hostname": ["hostname", "computer name", "host name"],
    "type": ["type", "category", "ci_type", "device type"],
    "manufacturer": ["manufacturer", "make", "brand"],
    "model": ["model", "model name"],
    "status": ["status", "status label"],
    "location": ["location", "site"],
    "assigned_to": ["assigned to", "checked out to", "assigned_to", "user", "owner", "assigned to email"],
    "department": ["department", "cost centre", "cost center"],
    "vendor": ["vendor", "supplier"],
    "purchase_date": ["purchase date", "purchase_date", "bought"],
    "purchase_cost": ["purchase cost", "purchase_cost", "cost", "price"],
    "warranty_end": ["warranty end", "warranty expires", "warranty_end", "warranty expiration"],
    "warranty_months": ["warranty", "warranty months", "warranty (months)"],
    "notes": ["notes", "description", "comments"],
}

TYPE_WORDS = {
    "laptop": "laptop",
    "laptops": "laptop",
    "notebook": "laptop",
    "notebooks": "laptop",
    "desktop": "desktop",
    "desktops": "desktop",
    "workstation": "desktop",
    "workstations": "desktop",
    "pc": "desktop",
    "server": "server",
    "servers": "server",
    "vm": "virtual_machine",
    "virtual machine": "virtual_machine",
    "virtual machines": "virtual_machine",
    "network": "network",
    "networking": "network",
    "switch": "network",
    "switches": "network",
    "router": "network",
    "firewall": "network",
    "access point": "network",
    "network gear": "network",
    "printer": "printer",
    "printers": "printer",
    "phone": "phone",
    "phones": "phone",
    "mobile": "phone",
    "mobile phones": "phone",
    "mobile phone": "phone",
    "tablet": "phone",
    "tablets": "phone",
    "monitor": "monitor",
    "monitors": "monitor",
    "display": "monitor",
    "displays": "monitor",
    "peripheral": "peripheral",
    "peripherals": "peripheral",
    "accessory": "peripheral",
    "accessories": "peripheral",
}

STATUS_WORDS = {
    "in stock": "in_stock",
    "in_stock": "in_stock",
    "ready to deploy": "in_stock",
    "pending": "in_stock",
    "available": "in_stock",
    "deployable": "in_stock",
    "in use": "in_use",
    "in_use": "in_use",
    "deployed": "in_use",
    "assigned": "in_use",
    "in repair": "in_repair",
    "in_repair": "in_repair",
    "out for repair": "in_repair",
    "broken": "in_repair",
    "out for diagnostics": "in_repair",
    "retired": "retired",
    "archived": "retired",
    "disposed": "disposed",
    "lost/stolen": "disposed",
    "lost": "disposed",
    "stolen": "disposed",
    "planned": "planned",
    "on order": "planned",
}


@dataclass
class Report:
    total: int = 0
    create: int = 0
    update: int = 0
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    columns: dict[str, str] = field(default_factory=dict)
    new_lookups: dict[str, list[str]] = field(default_factory=lambda: {"models": [], "locations": [], "vendors": []})

    def as_dict(self) -> dict:
        return self.__dict__


def _map_headers(headers: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    lowered = {h.strip().lower(): h for h in headers if h}
    for key, names in ALIASES.items():
        for n in names:
            if n in lowered:
                found[key] = lowered[n]
                break
    return found


def _date(value: str) -> date | None:
    value = value.strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d %b %Y", "%b %d, %Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{value}' isn't a date Backroom can read. Use YYYY-MM-DD.")


def _money(value: str) -> Decimal | None:
    cleaned = re.sub(r"[^\d.\-]", "", value or "")
    if not cleaned:
        return None
    try:
        amount = Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError(f"'{value}' isn't an amount.") from exc
    if amount < 0:
        raise ValueError("Cost can't be negative.")
    return amount


def _find(db: Session, cls, name: str):
    return db.scalars(select(cls).where(func.lower(cls.name) == name.strip().lower())).first()


def _person(db: Session, value: str) -> User | None:
    v = value.strip()
    if not v:
        return None
    if "@" in v:
        return db.scalars(select(User).where(func.lower(User.email) == v.lower())).first()
    matches = db.scalars(select(User).where(func.lower(User.name) == v.lower())).unique().all()
    return matches[0] if len(matches) == 1 else None


def run(db: Session, raw: bytes, actor, commit: bool) -> Report:
    rep = Report()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    reader = csv.DictReader(io.StringIO(text))
    headers = reader.fieldnames or []
    cols = _map_headers(list(headers))
    rep.columns = cols
    if not cols.get("tag") and not cols.get("serial") and not cols.get("name"):
        rep.errors.append({"row": 1, "message": "Backroom needs an asset tag, serial or name column."})
        return rep

    seen_keys: set[str] = set()
    pending_models: dict[tuple[str, str], Model] = {}
    for i, row in enumerate(reader, start=2):
        if rep.total >= MAX_ROWS:
            rep.errors.append({"row": i, "message": f"Only the first {MAX_ROWS} rows are imported at once."})
            break
        get = lambda k, row=row: (row.get(cols[k]) or "").strip() if k in cols else ""  # noqa: E731
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        rep.total += 1
        try:
            tag, serial, name = get("tag") or None, get("serial") or None, get("name")
            if not (tag or serial or name):
                raise ValueError("Give each row an asset tag, serial or name.")
            key = (tag or serial or name).lower()
            if key in seen_keys:
                raise ValueError(f"{tag or serial or name} appears twice in this file.")
            seen_keys.add(key)

            existing = None
            if tag:
                existing = db.scalars(
                    select(ConfigurationItem).where(func.lower(ConfigurationItem.tag) == tag.lower())
                ).first()
            if existing is None and serial:
                existing = db.scalars(
                    select(ConfigurationItem).where(func.lower(ConfigurationItem.serial) == serial.lower())
                ).first()

            raw_type = get("type").lower()
            ci_type = TYPE_WORDS.get(raw_type) or (raw_type if raw_type in HARDWARE_TYPES else None)
            if ci_type is None:
                if existing is not None:
                    ci_type = existing.ci_type
                elif raw_type:
                    raise ValueError(f"Type '{get('type')}' isn't a device type Backroom knows.")
                else:
                    raise ValueError("Give each new device a type, such as Laptop or Server.")

            status = None
            if get("status"):
                status = STATUS_WORDS.get(get("status").lower())
                if status is None:
                    rep.warnings.append({"row": i, "message": f"Status '{get('status')}' read as In stock."})
                    status = "in_stock"

            purchase_date = _date(get("purchase_date"))
            cost = _money(get("purchase_cost"))
            warranty_end = _date(get("warranty_end"))
            if warranty_end is None and get("warranty_months") and purchase_date:
                try:
                    warranty_end = add_months(purchase_date, int(float(get("warranty_months"))))
                except ValueError as exc:
                    raise ValueError(f"Warranty '{get('warranty_months')}' should be a number of months.") from exc

            model = None
            if get("model"):
                manu = get("manufacturer") or "Unknown"
                mkey = (manu.lower(), get("model").lower())
                model = (
                    pending_models.get(mkey)
                    or db.scalars(
                        select(Model).where(
                            func.lower(Model.manufacturer) == mkey[0], func.lower(Model.name) == mkey[1]
                        )
                    ).first()
                )
                if model is None:
                    model = Model(
                        manufacturer=manu,
                        name=get("model"),
                        ci_type=ci_type,
                        refresh_months=60 if ci_type in ("server", "network") else 48,
                    )
                    pending_models[mkey] = model
                    rep.new_lookups["models"].append(f"{manu} {get('model')}")
                    if commit:
                        db.add(model)
                        db.flush()
                elif model.ci_type != ci_type:
                    raise ValueError(f"Model {model.name} is a {model.ci_type.replace('_', ' ')}, not a {ci_type}.")

            location = None
            if get("location"):
                location = _find(db, Location, get("location"))
                if location is None:
                    if get("location") not in rep.new_lookups["locations"]:
                        rep.new_lookups["locations"].append(get("location"))
                    if commit:
                        location = Location(name=get("location"), kind="office")
                        db.add(location)
                        db.flush()
            vendor = None
            if get("vendor"):
                vendor = _find(db, Vendor, get("vendor"))
                if vendor is None:
                    if get("vendor") not in rep.new_lookups["vendors"]:
                        rep.new_lookups["vendors"].append(get("vendor"))
                    if commit:
                        vendor = Vendor(name=get("vendor"))
                        db.add(vendor)
                        db.flush()
            dept = _find(db, Department, get("department")) if get("department") else None
            if get("department") and dept is None:
                rep.warnings.append(
                    {"row": i, "message": f"Department '{get('department')}' isn't set up; left empty."}
                )
            person = _person(db, get("assigned_to"))
            if get("assigned_to") and person is None:
                rep.warnings.append({"row": i, "message": f"No one called '{get('assigned_to')}'; not checked out."})

            if existing is not None and existing.ci_type != ci_type:
                raise ValueError(f"{existing.name} is already recorded as a {existing.ci_type.replace('_', ' ')}.")
            if existing is not None:
                rep.update += 1
            else:
                rep.create += 1
            if not commit:
                continue

            ci = existing or ConfigurationItem(ci_type=ci_type, name="", status="in_stock")
            before = audit.snapshot(ci) if existing else None
            ci.tag = tag or ci.tag
            ci.serial = serial or ci.serial
            ci.hostname = get("hostname") or ci.hostname
            ci.name = name or ci.name or (f"{model.manufacturer} {model.name}" if model else (tag or serial or ""))
            if model is not None:
                ci.model_id = model.id
            if location is not None:
                ci.location_id = location.id
            if vendor is not None:
                ci.vendor_id = vendor.id
            if dept is not None:
                ci.department_id = dept.id
            ci.purchase_date = purchase_date or ci.purchase_date
            ci.purchase_cost = cost if cost is not None else ci.purchase_cost
            ci.warranty_end = warranty_end or ci.warranty_end
            if get("notes"):
                ci.description = get("notes")
            if existing is None:
                db.add(ci)
            db.flush()
            db.refresh(ci)
            if ci.refresh_due is None:
                ci.refresh_due = default_refresh_due(ci)
            open_a = db.scalars(
                select(Assignment).where(Assignment.ci_id == ci.id, Assignment.returned_at.is_(None))
            ).first()
            if person is not None and open_a is None and (status in (None, "in_use")):
                db.add(Assignment(ci_id=ci.id, user_id=person.id, checked_out_by=actor.id, note="Imported"))
                ci.status, ci.owner_id = "in_use", person.id
                ci.department_id = ci.department_id or person.department_id
            elif status is not None and open_a is None:
                ci.status = "in_stock" if status == "in_use" else status
                if status in ("retired", "disposed"):
                    ci.retired_at = datetime.now(UTC)
            db.flush()
            if existing:
                b, a = audit.diff(before or {}, audit.snapshot(ci))
                if a:
                    audit.record(db, actor, "import", "ci", ci.id, f"Updated {ci.name} from a CSV import", b, a)
            else:
                audit.record(
                    db, actor, "import", "ci", ci.id, f"Added {ci.name} from a CSV import", None, audit.snapshot(ci)
                )
        except ValueError as exc:
            rep.errors.append({"row": i, "message": str(exc)})
    return rep
