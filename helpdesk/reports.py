"""
Reports blueprint: downloadable exports of ticket data.

Routes:
    /tickets/export   GET   endpoint "reports.export_tickets"
"""

import csv
import io

from flask import Blueprint, Response

import database as db
from csv_export import build_tickets_csv, safe_cell

from . import clock
from .auth import login_required, staff_required
from .ticket_filters import current_ticket_filters

bp = Blueprint("reports", __name__)


def _sla_rate(met, assessed):
    return f"{100 * met / assessed:.1f}" if assessed else ""


@bp.route("/reports/staff.csv")
@login_required
@staff_required
def export_staff():
    """Download current staff workload and first resolution results."""
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    now = clock.utc_now()
    writer.writerow(["Active staff", "Active assignments", "First resolutions", "Average resolution (min)",
                     "Currently assigned SLA met", "Currently assigned SLA assessed",
                     "Currently assigned SLA compliance (%)"])
    for name, active, resolved, minutes, met, assessed in db.staff_performance(now):
        writer.writerow([safe_cell(name), active, resolved, minutes, met, assessed, _sla_rate(met, assessed)])
    return _csv_download(output.getvalue(), "helpdesk-staff", now)


@bp.route("/reports/monthly.csv")
@login_required
def export_monthly():
    """Export the same owner-scoped monthly totals as the dashboard."""
    now = clock.utc_now()
    rows = db.monthly_performance(current_ticket_filters()["username"], now=now)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Creation month (UTC)", "Opened", "Resolved or closed", "Average first response (min)",
                     "SLA met", "SLA assessed", "SLA compliance (%)"])
    for row in rows:
        rate = _sla_rate(row["met"], row["assessed"])
        writer.writerow([row["month"], row["opened"], row["completed"], row["response_minutes"],
                         row["met"], row["assessed"], rate])
    return _csv_download(output.getvalue(), "helpdesk-monthly", now)


@bp.route("/tickets/export")
@login_required
def export_tickets():
    """Download every ticket the user may see that matches the filters."""

    filters = current_ticket_filters()

    # One UTC moment for the SLA filter and the filename timestamp
    now = clock.utc_now()

    # All matching tickets, not one dashboard page. Ownership is part of
    # the SQL WHERE clause, so other users' tickets are never loaded.
    # An ?sla= filter selects which tickets are exported, and each row's
    # SLA columns come from the same SQL as the dashboard, both evaluated
    # at `now`, so the file always matches what the dashboard showed.
    tickets = db.search_tickets(**filters, include_sla=True, now=now)

    csv_text = build_tickets_csv(tickets)

    return _csv_download(csv_text, "helpdesk-tickets", now)


def _csv_download(csv_text, prefix, now):
    # The filename is generated here, never taken from the request
    timestamp = now.strftime("%Y%m%d-%H%M%S")
    filename = f"{prefix}-{timestamp}.csv"

    return Response(
        # utf-8-sig adds a byte order mark so Excel reads UTF-8 correctly
        csv_text.encode("utf-8-sig"),
        content_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            # Ticket data must not be kept by shared caches or proxies
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff"
        }
    )
