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


def due_report(store: Store, *, today: str,
               window_days: int = 30) -> dict[str, object]:
    """Expected foalings, rechecks, and bookings due by horizon."""
    day = parse_iso_date(today, "today")
    window = require_int(window_days, "window_days", minimum=0, maximum=365)
    horizon = add_days(day, window)
    foalings = _due_rows(
        store,
        "SELECT p.ref AS check_ref, c.ref AS covering_ref,"
        " m.ref AS mare_ref, m.name AS mare_name,"
        " s.ref AS stallion_ref, p.expected_foaling_on"
        " FROM pregnancy_checks p"
        " JOIN coverings c ON c.id = p.covering_id"
        " JOIN horses m ON m.id = p.mare_id"
        " JOIN horses s ON s.id = c.stallion_id"
        f" WHERE p.result = 'in_foal' AND {_LATEST} AND {_NO_FOALING}"
        " AND p.expected_foaling_on <= ?"
        " ORDER BY p.expected_foaling_on, m.name",
        (horizon,), day, "expected_foaling_on")
    checks = _due_rows(
        store,
        "SELECT p.ref AS check_ref, c.ref AS covering_ref,"
        " m.ref AS mare_ref, m.name AS mare_name, p.result,"
        " p.next_check_on FROM pregnancy_checks p"
        " JOIN coverings c ON c.id = p.covering_id"
        " JOIN horses m ON m.id = p.mare_id"
        f" WHERE p.next_check_on IS NOT NULL AND {_LATEST} AND {_NO_FOALING}"
        " AND p.result IN ('in_foal', 'inconclusive')"
        " AND p.next_check_on <= ? ORDER BY p.next_check_on, m.name",
        (horizon,), day, "next_check_on")
    bookings = _due_rows(
        store,
        "SELECT c.ref AS covering_ref, m.ref AS mare_ref,"
        " m.name AS mare_name, s.ref AS stallion_ref,"
        " s.name AS stallion_name, c.method, c.covering_on, c.fee_cents"
        " FROM coverings c JOIN horses m ON m.id = c.mare_id"
        " JOIN horses s ON s.id = c.stallion_id"
        " WHERE c.status = 'booked' AND c.covering_on <= ?"
        " ORDER BY c.covering_on, m.name",
        (horizon,), day, "covering_on")
    return {"today": day, "window_days": window, "horizon": horizon,
            "expected_foalings": foalings,
            "expected_foaling_count": len(foalings),
            "checks_due": checks, "checks_due_count": len(checks),
            "booked_coverings": bookings,
            "booked_covering_count": len(bookings)}
