"""Turns an agent's inventory report into CMDB facts and a software list."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backroom.models import Agent, ConfigurationItem, Model, SoftwareInstall
from backroom.services import desk

# Values firmware puts in the serial field when the maker didn't set one.
JUNK_SERIALS = {
    "",
    "0",
    "00000000",
    "none",
    "n/a",
    "na",
    "default string",
    "to be filled by o.e.m.",
    "system serial number",
    "not specified",
    "not applicable",
    "123456789",
    "chassis serial number",
    "unknown",
}
CHASSIS_TYPES = {"laptop": "laptop", "desktop": "desktop", "server": "server", "vm": "virtual_machine"}


def clean_serial(serial: str | None) -> str | None:
    s = (serial or "").strip()
    return None if s.lower() in JUNK_SERIALS or len(s) < 4 else s[:80]


def find_item(db: Session, hostname: str, serial: str | None) -> ConfigurationItem | None:
    """The record this computer already has, by serial first, then by host name."""
    if serial:
        ci = db.scalars(select(ConfigurationItem).where(func.lower(ConfigurationItem.serial) == serial.lower())).first()
        if ci is not None:
            return ci
    return db.scalars(
        select(ConfigurationItem).where(
            func.lower(ConfigurationItem.hostname) == hostname.lower(),
            ConfigurationItem.ci_type.in_(("laptop", "desktop", "server", "virtual_machine")),
            ConfigurationItem.status.not_in(("retired", "disposed")),
        )
    ).first()


def new_item(db: Session, inv: dict) -> ConfigurationItem:
    hw = inv.get("hardware") or {}
    ci_type = CHASSIS_TYPES.get(hw.get("chassis") or "", "desktop")
    model = None
    if hw.get("manufacturer") and hw.get("model"):
        model = db.scalars(
            select(Model).where(
                func.lower(Model.manufacturer) == hw["manufacturer"].lower(),
                func.lower(Model.name) == hw["model"].lower(),
            )
        ).first()
    ci = ConfigurationItem(
        ci_type=model.ci_type if model else ci_type,
        name=inv["hostname"][:160],
        status="in_use",
        model_id=model.id if model else None,
    )
    db.add(ci)
    db.flush()
    return ci


def apply(db: Session, agent: Agent, ci: ConfigurationItem, inv: dict, ip: str | None) -> dict:
    """Writes the report. Returns counts for the audit trail."""
    now = desk.now()
    hw = inv.get("hardware") or {}
    serial = clean_serial(hw.get("serial"))
    if ci.serial is None and serial:
        taken = db.scalar(
            select(ConfigurationItem.id).where(
                func.lower(ConfigurationItem.serial) == serial.lower(), ConfigurationItem.id != ci.id
            )
        )
        if not taken:
            ci.serial = serial
    ci.hostname = inv["hostname"][:120]
    ci.facts = {
        "os": inv.get("os") or {},
        "hardware": {
            k: hw.get(k)
            for k in ("manufacturer", "model", "chassis", "cpu", "cores", "memory_mb", "disks")
            if hw.get(k) is not None
        },
        "serial_reported": (hw.get("serial") or "")[:80] or None,
        "network": inv.get("network") or [],
        "last_user": inv.get("last_user"),
        "uptime_seconds": inv.get("uptime_seconds"),
        "agent_version": inv.get("agent_version"),
        "reported_at": now.isoformat(),
    }
    ci.last_seen_at = now
    agent.hostname = ci.hostname
    agent.os_family = (inv.get("os") or {}).get("family", "unknown")[:20]
    agent.agent_version = (inv.get("agent_version") or "unknown")[:20]
    agent.last_report_at = now
    agent.last_ip = ip
    agent.reports += 1

    seen: dict[tuple[str, str], dict] = {}
    for s in inv.get("software") or []:
        name = (s.get("name") or "").strip()[:255]
        if not name:
            continue
        key = (name, (s.get("version") or "").strip()[:80])
        seen.setdefault(key, s)
    existing = {
        (r.name, r.version): r for r in db.scalars(select(SoftwareInstall).where(SoftwareInstall.ci_id == ci.id))
    }
    gone = [r.id for k, r in existing.items() if k not in seen]
    if gone:
        db.execute(delete(SoftwareInstall).where(SoftwareInstall.id.in_(gone)))
    added = 0
    for key, s in seen.items():
        row = existing.get(key)
        if row is not None:
            row.last_seen_at = now
            if s.get("publisher") and not row.publisher:
                row.publisher = s["publisher"][:160]
        else:
            db.add(
                SoftwareInstall(
                    ci_id=ci.id,
                    name=key[0],
                    version=key[1],
                    publisher=(s.get("publisher") or None) and s["publisher"][:160],
                    first_seen_at=now,
                    last_seen_at=now,
                )
            )
            added += 1
    return {"software": len(seen), "added": added, "removed": len(gone)}


def stale_before(days: int = 3) -> datetime:
    from datetime import timedelta

    return desk.now() - timedelta(days=days)
