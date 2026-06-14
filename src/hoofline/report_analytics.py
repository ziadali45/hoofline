"""Live analytics over existing domains (group 16), half-open periods.

Rows plus KPIs with numerator/denominator beside every bp value;
nothing writes here -- persistence is :mod:`hoofline.report_runs`.
"""

from __future__ import annotations

from datetime import date

from hoofline.report_common import group_by, kpi, period, row
from hoofline.store import Store


def _days(start: date, end: date, lo: date, hi: date) -> int:
    """Overlap days of ``[start, end)`` with ``[lo, hi)``; never negative."""
    return max(0, (min(end, hi) - max(start, lo)).days)


def occupancy(
    store: Store, *, period_start: str, period_end: str, params: dict[str, object] | None = None
) -> dict[str, object]:
    """Occupied box-days over available (non-retired) box-days."""
    first, last = period(period_start, period_end)
    grouping = group_by(params, ("none", "barn", "kind"))
    days = (last - first).days
    boxes = store.query(
        "SELECT id, barn, kind FROM boxes WHERE status != 'retired' ORDER BY barn, kind, id"
    )
    available: dict[str, int] = {}
    box_group: dict[int, str] = {}
    for box in boxes:
        key = "all" if grouping == "none" else str(box[grouping])
        box_group[int(str(box["id"]))] = key
        available[key] = available.get(key, 0) + days
    occupied: dict[str, int] = dict.fromkeys(available, 0)
    assignments = store.query(
        "SELECT box_id, from_date, to_date FROM box_assignments"
        " WHERE from_date < ? AND (to_date IS NULL OR to_date > ?)",
        (period_end, period_start),
    )
    for item in assignments:
        group_key = box_group.get(int(str(item["box_id"])))
        if group_key is None:  # retired box: excluded from both sides
            continue
        key = group_key
        start = date.fromisoformat(str(item["from_date"]))
        end = date.fromisoformat(str(item["to_date"])) if item["to_date"] else last
        occupied[key] += _days(start, end, first, last)
    rows = [
        row(
            key,
            key,
            count=occupied[key],
            numerator=occupied[key],
            denominator=available[key],
            detail={
                "occupied_box_days": occupied[key],
                "available_box_days": available[key],
                "days": days,
            },
        )
        for key in sorted(available)
    ]
    total_occupied, total_available = sum(occupied.values()), sum(available.values())
    return {
        "kind": "occupancy",
        "period_start": period_start,
        "period_end": period_end,
        "rows": rows,
        "total_cents": 0,
        "kpis": [kpi("occupancy_bp", total_occupied, total_available)],
    }


_REVENUE_GROUPS = {
    "none": "'all'",
    "code": "l.code",
    "month": "substr(i.issued_on, 1, 7)",
    "package": "COALESCE(c.package, 'none')",
}


def revenue(
    store: Store, *, period_start: str, period_end: str, params: dict[str, object] | None = None
) -> dict[str, object]:
    """Issued invoice-line revenue (amount + tax) by code/month/package."""
    period(period_start, period_end)
    grouping = group_by(params, tuple(_REVENUE_GROUPS))
    rows = store.query(
        f"SELECT {_REVENUE_GROUPS[grouping]} AS k, COUNT(*) AS lines,"
        " COUNT(DISTINCT i.id) AS invoices, SUM(l.amount_cents) AS subtotal,"
        " SUM(l.tax_cents) AS tax FROM invoice_lines l"
        " JOIN invoices i ON i.id = l.invoice_id"
        " LEFT JOIN contracts c ON c.id = COALESCE(l.contract_id, i.contract_id)"
        " WHERE i.status IN ('issued', 'part_paid', 'paid', 'overdue')"
        " AND i.issued_on >= ? AND i.issued_on < ? GROUP BY k ORDER BY k",
        (period_start, period_end),
    )
    breakdown = [
        row(
            str(r["k"]),
            str(r["k"]),
            count=int(str(r["lines"])),
            amount_cents=int(str(r["subtotal"])) + int(str(r["tax"])),
            detail={
                "subtotal_cents": int(str(r["subtotal"])),
                "tax_cents": int(str(r["tax"])),
                "invoices": int(str(r["invoices"])),
            },
        )
        for r in rows
    ]
    subtotal = sum(int(str(r["subtotal"])) for r in rows)
    tax = sum(int(str(r["tax"])) for r in rows)
    total = subtotal + tax
    return {
        "kind": "revenue",
        "period_start": period_start,
        "period_end": period_end,
        "rows": breakdown,
        "total_cents": total,
        "kpis": [
            kpi("revenue_cents", total, 1, unit="cents", value_cents=total),
            kpi("tax_share_bp", tax, total),
        ],
    }


_LESSON_GROUPS = {"none": "'all'", "instructor": "i.ref", "type": "t.code"}


def lessons(
    store: Store, *, period_start: str, period_end: str, params: dict[str, object] | None = None
) -> dict[str, object]:
    """Lesson utilization: completed over settled (done/cancelled/no-show)."""
    period(period_start, period_end)
    grouping = group_by(params, tuple(_LESSON_GROUPS))
    rows = store.query(
        f"SELECT {_LESSON_GROUPS[grouping]} AS k, COUNT(*) AS total,"
        " SUM(l.status = 'completed') AS completed,"
        " SUM(l.status = 'cancelled') AS cancelled,"
        " SUM(l.status = 'no_show') AS no_show, SUM(l.status = 'booked') AS booked,"
        " SUM(CASE WHEN l.status = 'completed' THEN l.price_cents ELSE 0 END) AS cents"
        " FROM lessons l JOIN instructors i ON i.id = l.instructor_id"
        " JOIN lesson_types t ON t.id = l.type_id"
        " WHERE substr(l.starts_at, 1, 10) >= ? AND substr(l.starts_at, 1, 10) < ?"
        " GROUP BY k ORDER BY k",
        (period_start, period_end),
    )
    breakdown = []
    for r in rows:
        settled = sum(int(str(r[s])) for s in ("completed", "cancelled", "no_show"))
        breakdown.append(
            row(
                str(r["k"]),
                str(r["k"]),
                count=int(str(r["total"])),
                amount_cents=int(str(r["cents"])),
                numerator=int(str(r["completed"])),
                denominator=settled,
                detail={s: int(str(r[s])) for s in ("completed", "cancelled", "no_show", "booked")},
            )
        )
    completed = sum(int(str(r["completed"])) for r in rows)
    settled = sum(int(str(r[s])) for r in rows for s in ("completed", "cancelled", "no_show"))
    total_cents = sum(int(str(r["cents"])) for r in rows)
    return {
        "kind": "lessons",
        "period_start": period_start,
        "period_end": period_end,
        "rows": breakdown,
        "total_cents": total_cents,
        "kpis": [
            kpi("lesson_utilization_bp", completed, settled),
            kpi("lesson_revenue_cents", total_cents, 1, unit="cents", value_cents=total_cents),
        ],
    }
