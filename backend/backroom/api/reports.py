"""Money view, CSV import and export, and maintenance actions."""

import csv
import io
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from backroom.api.cmdb import _ci_query
from backroom.api.system import get_settings_map, org_today
from backroom.auth import DB, Principal, require
from backroom.errors import Problem
from backroom.models import Licence
from backroom.services import alerts as alert_service
from backroom.services import audit, desk_reports, importer, reports
from backroom.services.cmdb import annual_cost

router = APIRouter(tags=["reports"])
Reader = Annotated[Principal, Depends(require("agent", "approver", "auditor"))]
Agent = Annotated[Principal, Depends(require("agent"))]
DeskReader = Annotated[Principal, Depends(require("agent", "auditor"))]


@router.get("/reports/costs")
def report_costs(db: DB, _: Reader, year: int | None = None) -> dict:
    year = year or datetime.now(UTC).year
    if not 1990 <= year <= 2100:
        raise Problem(422, "Pick a year between 1990 and 2100.", code="bad_year")
    return {**reports.costs(db, year), "currency": get_settings_map(db)["currency"]}


@router.get("/reports/seat-usage")
def report_seats(db: DB, _: Reader) -> dict:
    return {**reports.seat_usage(db), "currency": get_settings_map(db)["currency"]}


@router.get("/reports/refresh-forecast")
def report_refresh(db: DB, _: Reader) -> dict:
    return {**reports.refresh_forecast(db, today=org_today(db)), "currency": get_settings_map(db)["currency"]}


@router.get("/reports/desk")
def report_desk(db: DB, _: DeskReader, start: date | None = None, end: date | None = None) -> dict:
    """Volume, SLA attainment, backlog and time to resolve. Defaults to the last 30 days."""
    today = org_today(db)
    end = end or today
    start = start or end - timedelta(days=29)
    if start > end:
        raise Problem(422, "The start date is after the end date.", code="bad_range")
    if (end - start).days > 366:
        raise Problem(422, "Pick a range of a year or less.", code="bad_range")
    return desk_reports.desk_report(db, start, end, get_settings_map(db)["timezone"])


@router.post("/alerts/scan")
def scan_alerts(db: DB, p: Agent) -> dict:
    lead = max(get_settings_map(db)["alert_lead_days"])
    result = alert_service.scan(db, lead, org_today(db))
    audit.record(
        db, p, "scan", "alert", None, f"Ran the alert scan: {result['opened']} new, {result['resolved']} resolved"
    )
    db.commit()
    return result


MAX_UPLOAD = 5 * 1024 * 1024


@router.post("/imports/items")
async def import_items(
    db: DB, p: Agent, file: Annotated[UploadFile, File()], commit: Annotated[bool, Form()] = False
) -> dict:
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise Problem(413, "The file is over 5 MB. Split it into smaller files.", code="too_large")
    rep = importer.run(db, raw, p, commit=commit)
    if commit:
        if rep.errors:
            db.rollback()
            raise Problem(
                422,
                f"{len(rep.errors)} rows have problems, so nothing was imported.",
                code="import_errors",
                errors=[{"field": f"row {e['row']}", "message": e["message"]} for e in rep.errors[:50]],
            )
        audit.record(
            db,
            p,
            "import",
            "ci",
            None,
            f"Imported {rep.create} new and {rep.update} updated devices from {file.filename or 'a CSV'}",
        )
        db.commit()
    else:
        db.rollback()
    return {**rep.as_dict(), "committed": commit}


def _csv_response(rows: list[list], filename: str) -> StreamingResponse:
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"content-disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/exports/items.csv")
def export_items(
    db: DB,
    _: Reader,
    q: str | None = None,
    ci_type: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    include_retired: bool = False,
) -> StreamingResponse:
    stmt = _ci_query(q, ci_type, kind, status, None, None, None, None, None, None, include_retired)
    rows = [
        [
            "Tag",
            "Name",
            "Type",
            "Status",
            "Serial",
            "Hostname",
            "Manufacturer",
            "Model",
            "Location",
            "Assigned to",
            "Department",
            "Vendor",
            "Purchase date",
            "Purchase cost",
            "Warranty end",
            "Refresh due",
        ]
    ]
    for ci in db.scalars(stmt.order_by("name")).unique():
        rows.append(
            [
                ci.tag or "",
                ci.name,
                ci.ci_type,
                ci.status,
                ci.serial or "",
                ci.hostname or "",
                ci.model.manufacturer if ci.model else "",
                ci.model.name if ci.model else "",
                ci.location.name if ci.location else "",
                ci.owner.email if ci.owner else "",
                ci.department.name if ci.department else "",
                ci.vendor.name if ci.vendor else "",
                ci.purchase_date.isoformat() if ci.purchase_date else "",
                str(ci.purchase_cost or ""),
                ci.warranty_end.isoformat() if ci.warranty_end else "",
                ci.refresh_due.isoformat() if ci.refresh_due else "",
            ]
        )
    return _csv_response(rows, f"backroom-items-{date.today().isoformat()}.csv")


@router.get("/exports/licences.csv")
def export_licences(db: DB, _: Reader) -> StreamingResponse:
    rows = [
        [
            "Licence",
            "Publisher",
            "Product",
            "Type",
            "Billing",
            "Seats",
            "Cost",
            "Cost per year",
            "Start",
            "Renews",
            "Auto-renew",
            "Cancelled",
        ]
    ]
    for lic in db.scalars(select(Licence).order_by(Licence.name)).unique():
        rows.append(
            [
                lic.name,
                lic.product.publisher,
                lic.product.name,
                lic.licence_type,
                lic.billing,
                "" if lic.seats_total is None else lic.seats_total,
                str(lic.cost),
                str(annual_cost(lic)),
                lic.start_date.isoformat() if lic.start_date else "",
                lic.renewal_date.isoformat() if lic.renewal_date else "",
                "yes" if lic.auto_renew else "no",
                lic.cancelled_at.date().isoformat() if lic.cancelled_at else "",
            ]
        )
    return _csv_response(rows, f"backroom-licences-{date.today().isoformat()}.csv")
