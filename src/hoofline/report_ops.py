"""Operational analytics: feed cost, health compliance, staff hours."""

from __future__ import annotations

from hoofline.records import total
from hoofline.report_common import group_by, kpi, period, row
from hoofline.store import Store
from hoofline.validation import parse_iso_date, round_half_up_div


def feed_cost(store: Store, *, period_start: str, period_end: str,
              params: dict[str, object] | None = None) -> dict[str, object]:
    """Stock-issue value over resident horse-days (USD cents per day).

    Issue movements carry negative ``qty_x100``; each line values at
    ``round_half_up(-qty_x100 * unit_cost_cents / 100)``. Resident
    horse-days are the current resident count times period days --
    a stated snapshot approximation, never hidden.
    """
    first, last = period(period_start, period_end)
    grouping = group_by(params, ("none", "item", "kind"))
    key_sql = {"none": "'all'", "item": "i.ref", "kind": "i.kind"}[grouping]
    movements = store.query(
        f"SELECT {key_sql} AS k, m.qty_x100, m.unit_cost_cents"
        " FROM stock_movements m JOIN stock_items i ON i.id = m.item_id"
        " WHERE m.kind = 'issue' AND substr(m.at, 1, 10) >= ?"
        " AND substr(m.at, 1, 10) < ? ORDER BY k", (period_start, period_end))
    totals: dict[str, list[int]] = {}
    for movement in movements:
        qty, cost = int(str(movement["qty_x100"])), int(str(movement["unit_cost_cents"]))
        slot = totals.setdefault(str(movement["k"]), [0, 0, 0])
        slot[0] += 1
        slot[1] += -qty
        slot[2] += round_half_up_div(-qty * cost, 100)
    rows = [row(key, key, count=values[0], amount_cents=values[2],
                detail={"qty_x100": values[1]}) for key, values in sorted(totals.items())]
    total_cents = sum(values[2] for values in totals.values())
    residents = total(store, "horses WHERE status = 'resident'")
    horse_days = residents * (last - first).days
    per_day = round_half_up_div(total_cents, horse_days) if horse_days else None
    return {"kind": "feed_cost", "period_start": period_start, "period_end": period_end,
            "rows": rows, "total_cents": total_cents,
            "kpis": [kpi("feed_cost_per_horse_day_cents", total_cents, horse_days,
                         unit="cents_per_day", value_cents=per_day),
                     kpi("feed_issue_cents", total_cents, 1, unit="cents",
                         value_cents=total_cents)]}


def _current_horses(store: Store, table: str, as_of: str) -> set[int]:
    rows = store.query(
        f"SELECT DISTINCT horse_id FROM {table}"
        " WHERE status = 'active' AND next_due_on >= ?", (as_of,))
    return {int(str(r["horse_id"])) for r in rows}


def health_compliance(store: Store, *, period_start: str, period_end: str, as_of: str,
                      params: dict[str, object] | None = None) -> dict[str, object]:
    """Resident horses current on both vaccination and worming at as-of."""
    period(period_start, period_end)
    group_by(params, ("none",))
    parse_iso_date(as_of, "as_of")
    residents = {int(str(r["id"])) for r in store.query(
        "SELECT id FROM horses WHERE status = 'resident'")}
    vacc = _current_horses(store, "vaccination_programmes", as_of) & residents
    worm = _current_horses(store, "worming_programmes", as_of) & residents
    both = vacc & worm
    rows = [row("vaccination", "vaccination current", count=len(vacc),
                numerator=len(vacc), denominator=len(residents)),
            row("worming", "worming current", count=len(worm),
                numerator=len(worm), denominator=len(residents)),
            row("both", "both current", count=len(both),
                numerator=len(both), denominator=len(residents))]
    return {"kind": "health", "period_start": period_start, "period_end": period_end,
            "as_of": as_of, "rows": rows, "total_cents": 0,
            "kpis": [kpi("health_compliance_bp", len(both), len(residents))]}
