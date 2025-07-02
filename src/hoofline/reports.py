"""Occupancy, revenue, and arrears reports (derived, USD cents).

Occupancy is occupied box-days over available box-days (retired
boxes excluded; assignment ranges are half-open ``[from, to)``).
Revenue sums issued invoice lines (draft/void excluded) by livery
package and issued month. Arrears ageing buckets open balances by
days past due. Every ratio carries numerator and denominator.
"""

from __future__ import annotations

from datetime import date, timedelta

from hoofline.report_common import kpi, period
from hoofline.store import Store
from hoofline.validation import parse_iso_date


def occupancy_report(store: Store, *, start: str, end: str) -> dict[str, object]:
    first, last, days = period(start, end)
    boxes = store.query_one("SELECT COUNT(*) AS n FROM boxes WHERE status != 'retired'")
    available = int(str(boxes["n"])) * days if boxes else 0
    occupied = 0
    rows = store.query("SELECT from_date, to_date FROM box_assignments")
    for row in rows:
        begin = max(date.fromisoformat(str(row["from_date"])), first)
        until = date.fromisoformat(str(row["to_date"])) if row["to_date"] else last + timedelta(1)
        occupied += max(0, (min(until, last + timedelta(1)) - begin).days)
    return kpi(
        "occupancy", occupied, available,
        period_start=start, period_end=end, days=days,
        occupied_box_days=occupied, available_box_days=available,
    )  # fmt: skip


def revenue_report(store: Store, *, start: str, end: str) -> dict[str, object]:
    period(start, end)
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
    return kpi(
        "revenue", total, total + tax,
        period_start=start, period_end=end, currency="USD",
        revenue_cents=total, tax_cents=tax, gross_cents=total + tax, rows=rows,
    )  # fmt: skip


BUCKETS = ("0-30", "31-60", "61-90", "90+")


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
    buckets = {name: {"invoices": 0, "balance_cents": 0} for name in BUCKETS}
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
    return kpi(
        "arrears", overdue_total, total,
        today=today, currency="USD", total_balance_cents=total,
        overdue_cents=overdue_total, buckets=buckets, items=items,
    )  # fmt: skip
