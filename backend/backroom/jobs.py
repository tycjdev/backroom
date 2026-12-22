"""Background jobs on Postgres: a queue table plus recurring schedules, no Redis.

Handlers register by kind. The worker claims queued rows with FOR UPDATE SKIP LOCKED, so any number
of workers can run side by side and each job runs once.
"""

from __future__ import annotations

import logging
import socket
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backroom.models import Job, Schedule

log = logging.getLogger("backroom.jobs")
Handler = Callable[[Session, dict[str, Any]], None]
HANDLERS: dict[str, Handler] = {}
WORKER_ID = f"{socket.gethostname()}:{id(object())}"


def handler(kind: str):
    def wrap(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn

    return wrap


def enqueue(db: Session, kind: str, payload: dict[str, Any] | None = None, run_at: datetime | None = None) -> Job:
    job = Job(kind=kind, payload=payload or {}, run_at=run_at or datetime.now(UTC))
    db.add(job)
    return job


@dataclass(frozen=True)
class Recurring:
    name: str
    kind: str
    every: timedelta | None = None  # fixed interval
    daily_at: tuple[int, int] | None = None  # local (hour, minute) in the org's time zone

    def next_after(self, moment: datetime, tz: str) -> datetime:
        if self.every is not None:
            return moment + self.every
        assert self.daily_at is not None
        zone = ZoneInfo(tz)
        local = moment.astimezone(zone)
        candidate = local.replace(hour=self.daily_at[0], minute=self.daily_at[1], second=0, microsecond=0)
        if candidate <= local:
            candidate += timedelta(days=1)
        return candidate.astimezone(UTC)


RECURRING: list[Recurring] = []


def recurring(item: Recurring) -> None:
    RECURRING[:] = [r for r in RECURRING if r.name != item.name] + [item]


def _tz(db: Session) -> str:
    from backroom.api.system import get_settings_map

    return get_settings_map(db)["timezone"]


def sync_schedules(db: Session) -> None:
    """Makes sure every recurring job has a row; leaves existing next_run_at alone."""
    now = datetime.now(UTC)
    tz = _tz(db)
    existing = set(db.scalars(select(Schedule.name)))
    for r in RECURRING:
        if r.name not in existing:
            first = now + timedelta(seconds=5) if r.every else r.next_after(now, tz)
            db.add(Schedule(name=r.name, next_run_at=first))
    db.commit()


def run_due_schedules(db: Session) -> int:
    """Turns due schedules into queued jobs. Returns how many were queued."""
    now = datetime.now(UTC)
    tz = _tz(db)
    by_name = {r.name: r for r in RECURRING}
    rows = db.scalars(select(Schedule).where(Schedule.next_run_at <= now).with_for_update(skip_locked=True)).all()
    queued = 0
    for row in rows:
        r = by_name.get(row.name)
        if r is None:
            continue
        enqueue(db, r.kind, {"schedule": r.name})
        row.next_run_at = r.next_after(now, tz)
        queued += 1
    db.commit()
    return queued


def claim(db: Session) -> Job | None:
    job = db.scalars(
        select(Job)
        .where(Job.status == "queued", Job.run_at <= datetime.now(UTC))
        .order_by(Job.run_at, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if job is None:
        db.rollback()
        return None
    job.status = "running"
    job.locked_by = WORKER_ID
    job.attempts += 1
    db.commit()
    return job


def run_one(db: Session) -> bool:
    """Runs a single due job. Returns False when there was nothing to do."""
    job = claim(db)
    if job is None:
        return False
    fn = HANDLERS.get(job.kind)
    started = time.perf_counter()
    schedule_name = (job.payload or {}).get("schedule")
    try:
        if fn is None:
            raise RuntimeError(f"No handler for job kind {job.kind!r}")
        fn(db, job.payload or {})
        db.commit()
        status, error = "done", None
    except Exception as exc:  # noqa: BLE001 - every failure is recorded on the job
        db.rollback()
        status, error = "failed", f"{exc}\n{traceback.format_exc(limit=5)}"
        log.warning("job failed", extra={"job_id": job.id, "kind": job.kind, "error": str(exc)})
    ms = int((time.perf_counter() - started) * 1000)
    job = db.get(Job, job.id)
    assert job is not None
    if status == "failed" and job.attempts < job.max_attempts:
        job.status = "queued"
        job.run_at = datetime.now(UTC) + timedelta(seconds=min(3600, 15 * 2 ** (job.attempts - 1)))
    else:
        job.status = status
        job.finished_at = datetime.now(UTC)
    job.last_error = error
    job.locked_by = None
    if schedule_name:
        sched = db.get(Schedule, schedule_name)
        if sched is not None:
            sched.last_run_at = datetime.now(UTC)
            sched.last_status = status
            sched.last_error = error
            sched.last_ms = ms
    db.commit()
    return True


def drain(db: Session, limit: int = 1000) -> int:
    """Runs every due job now. Used by tests and the CLI."""
    count = 0
    while count < limit and run_one(db):
        count += 1
    return count


def prune(db: Session) -> None:
    db.execute(text("delete from jobs where status = 'done' and finished_at < now() - interval '14 days'"))
