"""Every background task and recurring schedule, registered in one place."""

from datetime import timedelta

from backroom import jobs


@jobs.handler("prune")
def _prune(db, payload):
    jobs.prune(db)


@jobs.handler("scan-alerts")
def _scan_alerts(db, payload):
    from backroom.api.system import get_settings_map, org_today
    from backroom.services.alerts import scan

    scan(db, max(get_settings_map(db)["alert_lead_days"]), org_today(db))


@jobs.handler("send-email")
def _send_email(db, payload):
    from backroom.services.mail import send

    send(db, int(payload["email_id"]))


@jobs.handler("poll-imap")
def _poll_imap(db, payload):
    from backroom.config import get_settings
    from backroom.services.mail import poll

    if get_settings().imap_host:
        poll(db)


@jobs.handler("sla-watch")
def _sla_watch(db, payload):
    from backroom.services.desk import sla_watch

    sla_watch(db)


@jobs.handler("webhook")
def _webhook(db, payload):
    from backroom.services.automation import run_delivery

    run_delivery(db, payload)


def register_all() -> None:
    jobs.recurring(jobs.Recurring(name="sla-watch", kind="sla-watch", every=timedelta(minutes=5)))
    jobs.recurring(jobs.Recurring(name="poll-imap", kind="poll-imap", every=timedelta(minutes=1)))
    jobs.recurring(jobs.Recurring(name="scan-alerts", kind="scan-alerts", daily_at=(5, 30)))
    jobs.recurring(jobs.Recurring(name="prune-jobs", kind="prune", every=timedelta(hours=6)))
