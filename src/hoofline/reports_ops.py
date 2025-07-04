"""Lesson, feed-cost, health, and staff KPI reports.

Lesson utilization is completed over non-cancelled lessons in the
period. Feed cost per horse-day divides issued stock value (USD
cents, x100 quantities rounded half-up per movement) by active
contract horse-days. Health compliance counts resident horses
current on both vaccination and worming programmes. Staff hours
group rota minutes by ISO week with overtime split out.
"""

from __future__ import annotations

from datetime import date

from hoofline.report_common import kpi, period
from hoofline.store import Store
from hoofline.validation import round_half_up_div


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


def _contract_horse_days(store: Store, first: date, last: date) -> int:
    total = 0
    rows = store.query(
        "SELECT starts_on, ends_on, ended_on FROM contracts"
        " WHERE status IN ('active', 'notice', 'ended')"
    )
    for row in rows:
        begin = max(date.fromisoformat(str(row["starts_on"])), first)
        end_value = row["ended_on"] or row["ends_on"]
        finish = date.fromisoformat(str(end_value)) if end_value else last
        total += max(0, (min(finish, last) - begin).days + 1) if finish >= begin else 0
    return total


def feed_cost_report(store: Store, *, start: str, end: str) -> dict[str, object]:
    first, last, _days = period(start, end)
    rows = store.query(
        "SELECT qty_x100, unit_cost_cents FROM stock_movements"
        " WHERE kind = 'issue' AND substr(at, 1, 10) BETWEEN ? AND ?",
        (start, end),
    )
    issue_cents = sum(
        round_half_up_div(abs(int(str(row["qty_x100"]))) * int(str(row["unit_cost_cents"])), 100)
        for row in rows
    )
    horse_days = _contract_horse_days(store, first, last)
    per_day = round_half_up_div(issue_cents, horse_days) if horse_days else None
    return kpi(
        "feed_cost", issue_cents, horse_days,
        period_start=start, period_end=end, currency="USD",
        issue_value_cents=issue_cents, horse_days=horse_days,
        cents_per_horse_day=per_day, movements=len(rows),
    )  # fmt: skip

