"""Yard occupancy, metrics, and invariant health data.

Occupancy is a snapshot on one yard date: occupied boxes over
boxes in ``available`` status (maintenance/retired boxes are not
sellable capacity), reported as numerator, denominator, and integer
basis points (half-up) -- never a bare percent. Metrics are plain
counters in the observability snapshot shape. Health data counts
invariant violations that service checks should have prevented
(overlapping assignments, over-capacity groups, overlapping
sessions); any violation is an error, stale open sessions a warning.
"""

from __future__ import annotations

from hoofline.store import Store
from hoofline.validation import parse_iso_date
from hoofline.yard_common import yard_today

YARD_TABLES = (
    "boxes", "paddocks", "box_assignments",
    "turnout_groups", "turnout_group_members", "turnout_sessions",
)


def _count(store: Store, sql: str, params: tuple[object, ...] = ()) -> int:
    row = store.query_one(sql, params)
    return int(str(row["n"])) if row else 0


def _by_status(store: Store, table: str) -> dict[str, int]:
    rows = store.query(f"SELECT status, COUNT(*) AS n FROM {table} GROUP BY status")
    return {str(row["status"]): int(str(row["n"])) for row in rows}


def yard_tables_present(store: Store) -> bool:
    """True when every yard table exists (migrations 20-24 applied)."""
    rows = store.query(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    )
    present = {str(row["name"]) for row in rows}
    return all(table in present for table in YARD_TABLES)
