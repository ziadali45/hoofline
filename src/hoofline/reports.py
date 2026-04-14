"""Reports & analytics: public facade over the report modules.

Saved definitions (:mod:`hoofline.report_definitions`), live
analytics (:mod:`hoofline.report_analytics`, ``report_ageing``,
``report_ops``), dispatch/summary (:mod:`hoofline.report_compute`),
runs and KPI snapshots (:mod:`hoofline.report_runs`,
``report_execute``), health/metrics (:mod:`hoofline.report_metrics`).
See ``docs/reports.md``.

The access-block KPI reports also live here: occupancy, revenue,
and arrears over inclusive periods (derived, USD cents), with
immutable snapshots in :mod:`hoofline.report_snapshots`. Their
ageing buckets (``bucket_for`` / ``ARREARS_BUCKETS``) predate the
analytics buckets (``ageing_bucket_for`` / ``BUCKETS``); both
spellings are kept because each is persisted in its own snapshots.
"""

from __future__ import annotations

from datetime import date, timedelta

from hoofline.report_ageing import ageing
from hoofline.report_ageing import bucket_for as ageing_bucket_for
from hoofline.report_analytics import lessons, occupancy, revenue
from hoofline.report_common import (
    BUCKETS,
    GROUPINGS,
    KINDS,
    RUN_STATUSES,
    STATUSES,
    bp,
    clean_params,
    period,
)
from hoofline.report_common import inclusive_period as _inclusive_period
from hoofline.report_common import kpi_payload as _kpi
from hoofline.report_compute import compute
from hoofline.report_definitions import (
    get_definition,
    list_definitions,
    set_definition,
    set_definition_status,
)
from hoofline.report_execute import run_definition
from hoofline.report_metrics import report_health, report_metrics, report_tables_present
from hoofline.report_ops import feed_cost, health_compliance, staff_hours
from hoofline.report_runs import (
    get_kpi,
    get_run,
    list_kpis,
    list_runs,
    snapshot_kpis,
)
from hoofline.store import Store
from hoofline.validation import parse_iso_date

__all__ = [
    "ARREARS_BUCKETS",
    "BUCKETS",
    "GROUPINGS",
    "KINDS",
    "RUN_STATUSES",
    "STATUSES",
    "ageing",
    "ageing_bucket_for",
    "arrears_report",
    "bp",
    "bucket_for",
    "clean_params",
    "compute",
    "feed_cost",
    "get_definition",
    "get_kpi",
    "get_run",
    "health_compliance",
    "lessons",
    "list_definitions",
    "list_kpis",
    "list_runs",
    "occupancy",
    "occupancy_report",
    "period",
    "report_health",
    "report_metrics",
    "report_tables_present",
    "revenue",
    "revenue_report",
    "run_definition",
    "set_definition",
    "set_definition_status",
    "snapshot_kpis",
    "staff_hours",
]


def occupancy_report(store: Store, *, start: str, end: str) -> dict[str, object]:
    first, last, days = _inclusive_period(start, end)
    boxes = store.query_one("SELECT COUNT(*) AS n FROM boxes WHERE status != 'retired'")
    available = int(str(boxes["n"])) * days if boxes else 0
    occupied = 0
    rows = store.query("SELECT from_date, to_date FROM box_assignments")
    for row in rows:
        begin = max(date.fromisoformat(str(row["from_date"])), first)
        until = date.fromisoformat(str(row["to_date"])) if row["to_date"] else last + timedelta(1)
        occupied += max(0, (min(until, last + timedelta(1)) - begin).days)
    return _kpi(
        "occupancy", occupied, available,
        period_start=start, period_end=end, days=days,
        occupied_box_days=occupied, available_box_days=available,
    )  # fmt: skip


def revenue_report(store: Store, *, start: str, end: str) -> dict[str, object]:
    _inclusive_period(start, end)
    rows = store.query(
        "SELECT COALESCE(c.package, 'other') AS package,"
        " substr(i.issued_on, 1, 7) AS month,"
        " SUM(l.amount_cents) AS amount_cents, SUM(l.tax_cents) AS tax_cents,"
        " COUNT(*) AS lines"
        " FROM invoice_lines l JOIN invoices i ON i.id = l.invoice_id"
        " LEFT JOIN contracts c ON c.id = l.contract_id"
        " WHERE i.status NOT IN ('draft', 'void')"
        " AND i.issued_on BETWEEN ? AND ?"
        " GROUP BY package, month ORDER BY month, package",
        (start, end),
    )
    total = sum(int(str(row["amount_cents"])) for row in rows)
    tax = sum(int(str(row["tax_cents"])) for row in rows)
    return _kpi(
        "revenue", total, total + tax,
        period_start=start, period_end=end, currency="USD",
        revenue_cents=total, tax_cents=tax, gross_cents=total + tax, rows=rows,
    )  # fmt: skip


ARREARS_BUCKETS = ("0-30", "31-60", "61-90", "90+")


def bucket_for(days_overdue: int) -> str:
    """Ageing bucket; not-yet-due balances sit in 0-30 (documented)."""
    if days_overdue <= 30:
        return "0-30"
    if days_overdue <= 60:
        return "31-60"
    return "61-90" if days_overdue <= 90 else "90+"


def arrears_report(store: Store, *, today: str) -> dict[str, object]:
    """Open balances (total - paid - credited) aged by due date."""
    as_of = date.fromisoformat(parse_iso_date(today, "today"))
    rows = store.query(
        "SELECT ref, owner_id, due_on, status,"
        " total_cents - paid_cents - credited_cents AS balance_cents"
        " FROM invoices WHERE status IN ('issued', 'part_paid', 'overdue')"
        " AND total_cents - paid_cents - credited_cents > 0 ORDER BY due_on, ref"
    )
    buckets = {name: {"invoices": 0, "balance_cents": 0} for name in ARREARS_BUCKETS}
    items: list[dict[str, object]] = []
    for row in rows:
        overdue = (as_of - date.fromisoformat(str(row["due_on"]))).days
        bucket = bucket_for(overdue)
        balance = int(str(row["balance_cents"]))
        buckets[bucket]["invoices"] += 1
        buckets[bucket]["balance_cents"] += balance
        items.append({**row, "days_overdue": overdue, "bucket": bucket})
    total = sum(int(str(item["balance_cents"])) for item in items)
    overdue_total = sum(
        int(str(item["balance_cents"])) for item in items if int(str(item["days_overdue"])) > 0
    )
    return _kpi(
        "arrears", overdue_total, total,
        today=today, currency="USD", total_balance_cents=total,
        overdue_cents=overdue_total, buckets=buckets, items=items,
    )  # fmt: skip
