"""Arrears ageing: open balances bucketed by days past due (USD cents)."""

from __future__ import annotations

from datetime import date

from hoofline.report_common import BUCKETS, as_of_date, group_by, kpi, period, row
from hoofline.store import Store


def bucket_for(days_overdue: int) -> str:
    """Ageing bucket for signed days overdue; boundaries inclusive."""
    for limit, bucket in (
        (-1, "not_due"),
        (30, "days_0_30"),
        (60, "days_31_60"),
        (90, "days_61_90"),
    ):
        if days_overdue <= limit:
            return bucket
    return "days_90_plus"


def _entry(invoice: dict[str, object], as_of_day: date) -> dict[str, object]:
    days = (as_of_day - date.fromisoformat(str(invoice["due_on"]))).days
    return {
        "invoice_id": int(str(invoice["id"])),
        "invoice_ref": str(invoice["ref"]),
        "owner_id": int(str(invoice["owner_id"])),
        "owner_ref": str(invoice["owner_ref"]),
        "bucket": bucket_for(days),
        "due_on": str(invoice["due_on"]),
        "days_overdue": days,
        "balance_cents": int(str(invoice["balance"])),
    }


def ageing(
    store: Store,
    *,
    period_start: str,
    period_end: str,
    as_of: str,
    params: dict[str, object] | None = None,
) -> dict[str, object]:
    period(period_start, period_end)
    grouping = group_by(params, ("none", "bucket", "owner"))
    as_of_day = as_of_date(as_of)
    invoices = store.query(
        "SELECT i.id, i.ref, i.owner_id, o.ref AS owner_ref, i.due_on,"
        " i.total_cents - i.paid_cents - i.credited_cents AS balance"
        " FROM invoices i JOIN owners o ON o.id = i.owner_id"
        " WHERE i.status IN ('issued', 'part_paid', 'overdue') AND i.due_on IS NOT NULL"
        " AND i.total_cents - i.paid_cents - i.credited_cents > 0 ORDER BY i.due_on, i.id"
    )
    entries = [_entry(invoice, as_of_day) for invoice in invoices]
    totals: dict[str, list[int]] = {}
    for entry in entries:
        key = str(entry["owner_ref"]) if grouping == "owner" else str(entry["bucket"])
        slot = totals.setdefault(key, [0, 0])
        slot[0], slot[1] = slot[0] + 1, slot[1] + int(str(entry["balance_cents"]))
    keys = BUCKETS if grouping != "owner" else tuple(sorted(totals))
    rows = [
        row(key, key, count=totals.get(key, [0, 0])[0], amount_cents=totals.get(key, [0, 0])[1])
        for key in keys
    ]
    total_balance = sum(int(str(e["balance_cents"])) for e in entries)
    overdue = sum(int(str(e["balance_cents"])) for e in entries if int(str(e["days_overdue"])) > 0)
    return {
        "kind": "ageing",
        "period_start": period_start,
        "period_end": period_end,
        "as_of": as_of,
        "rows": rows,
        "entries": entries,
        "total_cents": total_balance,
        "kpis": [
            kpi("arrears_cents", total_balance, 1, unit="cents", value_cents=total_balance),
            kpi("overdue_share_bp", overdue, total_balance),
        ],
    }
