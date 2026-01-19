"""Breeding reports: due list, season summary, metrics, health.

Due is always against an explicit ``today``: mares confirmed in
foal whose expected foaling falls inside the window (overdue
first), pregnancy rechecks coming due, and booked coverings
still to happen (stale bookings included). Season figures pin
numerator and denominator beside every basis-point rate. Money
is integer USD cents. See ``docs/breeding.md``.
"""

from __future__ import annotations

from hoofline.breeding_common import add_days, days_between
from hoofline.errors import ValidationError
from hoofline.records import (
    counts_by_status,
    invariant_health,
    missing_health,
    total,
)
from hoofline.records import scalar_int as _sum
from hoofline.records import table_present as _table_present
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_int

# Latest check per covering: no newer check for the same covering.
_LATEST = ("NOT EXISTS (SELECT 1 FROM pregnancy_checks newer"
           " WHERE newer.covering_id = p.covering_id"
           " AND (newer.checked_on > p.checked_on"
           " OR (newer.checked_on = p.checked_on AND newer.id > p.id)))")
_NO_FOALING = ("NOT EXISTS (SELECT 1 FROM foalings f"
               " WHERE f.covering_id = p.covering_id)")


def _due_rows(store: Store, sql: str, params: tuple[object, ...],
              today: str, date_key: str) -> list[dict[str, object]]:
    """Due rows annotated with signed days from ``today``."""
    rows = []
    for row in store.query(sql, params):
        item = dict(row)
        item["days_until"] = days_between(today, str(item[date_key]))
        item["overdue"] = str(item[date_key]) < today
        rows.append(item)
    return rows
