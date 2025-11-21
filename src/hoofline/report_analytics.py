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


def occupancy(store: Store, *, period_start: str, period_end: str,
              params: dict[str, object] | None = None) -> dict[str, object]:
    """Occupied box-days over available (non-retired) box-days."""
    first, last = period(period_start, period_end)
    grouping = group_by(params, ("none", "barn", "kind"))
    days = (last - first).days
    boxes = store.query(
        "SELECT id, barn, kind FROM boxes WHERE status != 'retired' ORDER BY barn, kind, id")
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
        (period_end, period_start))
    for item in assignments:
        key = box_group.get(int(str(item["box_id"])))
        if key is None:  # retired box: excluded from both sides
            continue
        start = date.fromisoformat(str(item["from_date"]))
        end = date.fromisoformat(str(item["to_date"])) if item["to_date"] else last
        occupied[key] += _days(start, end, first, last)
    rows = [row(key, key, count=occupied[key], numerator=occupied[key],
                denominator=available[key],
                detail={"occupied_box_days": occupied[key],
                        "available_box_days": available[key], "days": days})
            for key in sorted(available)]
    total_occupied, total_available = sum(occupied.values()), sum(available.values())
    return {"kind": "occupancy", "period_start": period_start, "period_end": period_end,
            "rows": rows, "total_cents": 0,
            "kpis": [kpi("occupancy_bp", total_occupied, total_available)]}
