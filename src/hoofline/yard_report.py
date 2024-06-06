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
    "boxes",
    "paddocks",
    "box_assignments",
    "turnout_groups",
    "turnout_group_members",
    "turnout_sessions",
)


def _count(store: Store, sql: str, params: tuple[object, ...] = ()) -> int:
    row = store.query_one(sql, params)
    return int(str(row["n"])) if row else 0


def _by_status(store: Store, table: str) -> dict[str, int]:
    rows = store.query(f"SELECT status, COUNT(*) AS n FROM {table} GROUP BY status")
    return {str(row["status"]): int(str(row["n"])) for row in rows}


def yard_tables_present(store: Store) -> bool:
    """True when every yard table exists (migrations 20-24 applied)."""
    rows = store.query("SELECT name FROM sqlite_master WHERE type = 'table'")
    present = {str(row["name"]) for row in rows}
    return all(table in present for table in YARD_TABLES)


def occupancy(store: Store, *, on_date: str | None = None) -> dict[str, object]:
    """Box/paddock/turnout occupancy snapshot for one yard date."""
    day = parse_iso_date(on_date, "on_date") if on_date is not None else yard_today()
    occupied = _count(
        store,
        "SELECT COUNT(DISTINCT box_id) AS n FROM box_assignments"
        " WHERE from_date <= ? AND (to_date IS NULL OR ? < to_date)",
        (day, day),
    )
    available = _count(store, "SELECT COUNT(*) AS n FROM boxes WHERE status = 'available'")
    bp = (2 * occupied * 10000 + available) // (2 * available) if available else None
    return {
        "on_date": day,
        "boxes_total": _count(store, "SELECT COUNT(*) AS n FROM boxes"),
        "boxes_by_status": _by_status(store, "boxes"),
        "boxes_occupied": occupied,
        "boxes_available": available,
        "occupancy_numerator": occupied,
        "occupancy_denominator": available,
        "occupancy_bp": bp,
        "paddocks_by_status": _by_status(store, "paddocks"),
        "paddock_capacity_open": _count(
            store,
            "SELECT COALESCE(SUM(capacity_horses), 0) AS n FROM paddocks WHERE status = 'open'",
        ),
        "groups_active": _count(
            store,
            "SELECT COUNT(*) AS n FROM turnout_groups WHERE status = 'active'",
        ),
        "sessions_out": _count(
            store,
            "SELECT COUNT(*) AS n FROM turnout_sessions WHERE status = 'out'",
        ),
        "horses_out": _count(
            store,
            "SELECT COUNT(DISTINCT h.horse_id) AS n FROM turnout_session_horses h"
            " JOIN turnout_sessions s ON s.id = h.session_id WHERE s.status = 'out'",
        ),
    }


def yard_metrics(store: Store) -> dict[str, object]:
    """Plain counters for the yard domain, observability-shaped."""
    counters: dict[str, int] = {}
    for table in ("boxes", "paddocks", "box_assignments", "turnout_groups", "turnout_sessions"):
        counters[f"yard_{table}_total"] = _count(store, f"SELECT COUNT(*) AS n FROM {table}")
        for status, amount in sorted(_by_status(store, table).items()):
            counters[f"yard_{table}_{status}"] = amount
    counters["yard_horses_out"] = _count(
        store,
        "SELECT COUNT(DISTINCT h.horse_id) AS n FROM turnout_session_horses h"
        " JOIN turnout_sessions s ON s.id = h.session_id WHERE s.status = 'out'",
    )
    return {"counters": counters, "durations": {}}


def _violations(store: Store) -> dict[str, int]:
    """Invariant violations service checks should have prevented."""
    overlapping_assignments = _count(
        store,
        "SELECT COUNT(*) AS n FROM box_assignments a"
        " JOIN box_assignments b ON b.id > a.id"
        " AND (b.box_id = a.box_id OR b.horse_id = a.horse_id)"
        " AND (a.to_date IS NULL OR b.from_date < a.to_date)"
        " AND (b.to_date IS NULL OR a.from_date < b.to_date)",
    )
    over_capacity = _count(
        store,
        "SELECT COUNT(*) AS n FROM turnout_groups g"
        " JOIN paddocks p ON p.id = g.paddock_id"
        " WHERE g.status = 'active' AND (SELECT COUNT(*)"
        " FROM turnout_group_members m WHERE m.group_id = g.id)"
        " > p.capacity_horses",
    )
    overlapping_sessions = _count(
        store,
        "SELECT COUNT(*) AS n FROM turnout_session_horses h1"
        " JOIN turnout_session_horses h2"
        " ON h2.horse_id = h1.horse_id AND h2.session_id > h1.session_id"
        " JOIN turnout_sessions s1 ON s1.id = h1.session_id"
        " JOIN turnout_sessions s2 ON s2.id = h2.session_id"
        " AND (s1.in_at IS NULL OR s2.out_at < s1.in_at)"
        " AND (s2.in_at IS NULL OR s1.out_at < s2.in_at)",
    )
    return {
        "overlapping_assignments": overlapping_assignments,
        "groups_over_capacity": over_capacity,
        "overlapping_sessions": overlapping_sessions,
    }


def yard_health(store: Store, *, on_date: str | None = None) -> dict[str, object]:
    """Health status/detail for the yard domain plus its metrics."""
    day = parse_iso_date(on_date, "on_date") if on_date is not None else yard_today()
    if not yard_tables_present(store):
        return {
            "status": "error",
            "detail": "yard tables missing; run init",
            "violations": {},
            "stale_open_sessions": 0,
        }
    violations = _violations(store)
    stale = _count(
        store,
        "SELECT COUNT(*) AS n FROM turnout_sessions WHERE status = 'out' AND yard_date < ?",
        (day,),
    )
    broken = {name: amount for name, amount in violations.items() if amount}
    if broken:
        detail = ", ".join(f"{name}={amount}" for name, amount in sorted(broken.items()))
        return {
            "status": "error",
            "detail": f"invariant violations: {detail}",
            "violations": violations,
            "stale_open_sessions": stale,
        }
    if stale:
        return {
            "status": "warn",
            "detail": f"{stale} turnout session(s) still out from before {day}",
            "violations": violations,
            "stale_open_sessions": stale,
        }
    return {
        "status": "ok",
        "detail": "yard invariants hold, no stale sessions",
        "violations": violations,
        "stale_open_sessions": stale,
    }
