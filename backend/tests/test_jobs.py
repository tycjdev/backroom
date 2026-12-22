from datetime import UTC, datetime, timedelta

from backroom import jobs
from backroom.models import Job, Schedule


def test_enqueue_and_drain(db):
    seen = []
    jobs.handler("test.echo")(lambda s, p: seen.append(p["n"]))
    for n in range(3):
        jobs.enqueue(db, "test.echo", {"n": n})
    db.commit()
    assert jobs.drain(db) == 3
    assert sorted(seen) == [0, 1, 2]
    assert {j.status for j in db.query(Job)} == {"done"}


def test_failed_job_retries_with_backoff_then_fails(db):
    def boom(s, p):
        raise ValueError("nope")

    jobs.handler("test.boom")(boom)
    job = jobs.enqueue(db, "test.boom")
    job.max_attempts = 2
    db.commit()
    assert jobs.run_one(db)
    db.refresh(job)
    assert job.status == "queued" and job.attempts == 1 and job.run_at > datetime.now(UTC)
    assert "nope" in job.last_error
    job.run_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert jobs.run_one(db)
    db.refresh(job)
    assert job.status == "failed" and job.attempts == 2


def test_unknown_kind_fails_cleanly(db):
    job = jobs.enqueue(db, "test.unknown")
    job.max_attempts = 1
    db.commit()
    jobs.run_one(db)
    db.refresh(job)
    assert job.status == "failed" and "No handler" in job.last_error


def test_schedules_queue_once_and_record_runs(db):
    runs = []
    jobs.handler("test.tick")(lambda s, p: runs.append(1))
    jobs.recurring(jobs.Recurring(name="test-tick", kind="test.tick", every=timedelta(minutes=10)))
    jobs.sync_schedules(db)
    sched = db.get(Schedule, "test-tick")
    sched.next_run_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert jobs.run_due_schedules(db) == 1
    assert jobs.run_due_schedules(db) == 0  # next run is 10 minutes away
    jobs.drain(db)
    db.refresh(sched)
    assert runs == [1] and sched.last_status == "done" and sched.last_ms is not None


def test_daily_schedule_uses_local_time():
    r = jobs.Recurring(name="x", kind="x", daily_at=(6, 0))
    # 2026-12-22 00:30 UTC is 08:30 in Manila, so the next 06:00 Manila is the next day, 22:00 UTC.
    nxt = r.next_after(datetime(2026, 12, 22, 0, 30, tzinfo=UTC), "Asia/Manila")
    assert nxt == datetime(2026, 12, 22, 22, 0, tzinfo=UTC)
