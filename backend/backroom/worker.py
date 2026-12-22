"""Background worker: `python -m backroom.worker`."""

import logging
import signal
import tempfile
import time
from pathlib import Path

from backroom import jobs
from backroom.config import get_settings
from backroom.db import session_factory
from backroom.logging_setup import configure
from backroom.tasks import register_all

log = logging.getLogger("backroom.worker")
_stop = False
# Touched after every pass that reached the database. The container's health check looks at its age.
HEARTBEAT = Path(tempfile.gettempdir()) / "backroom-worker"


def _graceful(*_):
    global _stop
    _stop = True


def main() -> None:
    settings = get_settings()
    configure(settings.log_level, settings.log_json)
    register_all()
    signal.signal(signal.SIGTERM, _graceful)
    signal.signal(signal.SIGINT, _graceful)
    Session = session_factory()
    with Session() as db:
        jobs.sync_schedules(db)
    log.info("worker started", extra={"worker": jobs.WORKER_ID, "kinds": sorted(jobs.HANDLERS)})
    last_schedule_check = 0.0
    while not _stop:
        try:
            with Session() as db:
                if time.monotonic() - last_schedule_check > 15:
                    jobs.run_due_schedules(db)
                    last_schedule_check = time.monotonic()
                worked = jobs.run_one(db)
            HEARTBEAT.touch()
        except Exception:
            log.exception("worker loop error")
            worked = False
            time.sleep(5)
        if not worked:
            time.sleep(1.0)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
