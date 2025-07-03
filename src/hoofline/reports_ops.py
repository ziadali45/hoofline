"""Lesson, feed-cost, health, and staff KPI reports.

Lesson utilization is completed over non-cancelled lessons in the
period. Feed cost per horse-day divides issued stock value (USD
cents, x100 quantities rounded half-up per movement) by active
contract horse-days. Health compliance counts resident horses
current on both vaccination and worming programmes. Staff hours
group rota minutes by ISO week with overtime split out.
"""

from __future__ import annotations

from hoofline.report_common import kpi, period
from hoofline.store import Store


def lessons_report(store: Store, *, start: str, end: str) -> dict[str, object]:
    period(start, end)
    rows = store.query(
        "SELECT status, COUNT(*) AS n FROM lessons"
        " WHERE substr(starts_at, 1, 10) BETWEEN ? AND ? GROUP BY status",
        (start, end),
    )
    counts = {str(row["status"]): int(str(row["n"])) for row in rows}
    completed = counts.get("completed", 0)
    booked = sum(n for status, n in counts.items() if status != "cancelled")
    return kpi(
        "lessons", completed, booked,
        period_start=start, period_end=end, completed=completed,
        booked=booked, by_status=counts,
    )  # fmt: skip

