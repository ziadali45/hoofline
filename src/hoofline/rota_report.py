"""Staff pay, rota metrics, and health invariants (group 10).

Pay accrues per approved entry as
``round_half_up(approved_minutes * hourly_cents_snapshot / 60)``,
rounded per entry in USD cents. Absent/swapped assignments and
unapproved entries earn nothing. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

from hoofline.rota_common import check_period, fetch_ref, total
from hoofline.store import Store
from hoofline.validation import round_half_up_div


def staff_pay(store: Store, *, staff_ref: str, from_date: str, to_date: str) -> dict[str, object]:
    """Approved-entry pay for one staff member over an inclusive period.

    The period matches the assignment date, so an overnight shift
    belongs to the day it started.
    """
    start, end = check_period(from_date, to_date)
    with store.transaction() as conn:
        staff = fetch_ref(conn, "staff", staff_ref)
        rows = conn.execute(
            "SELECT a.ref, a.date, a.shift_id, e.approved_minutes, e.hourly_cents,"
            " sh.code FROM time_entries e"
            " JOIN rota_assignments a ON a.id = e.assignment_id"
            " JOIN shifts sh ON sh.id = a.shift_id"
            " WHERE a.staff_id = ? AND e.status = 'approved'"
            " AND a.date BETWEEN ? AND ? ORDER BY a.date, a.starts_at, e.id",
            (staff["id"], start, end),
        ).fetchall()
        absent = conn.execute(
            "SELECT COUNT(*) FROM rota_assignments WHERE staff_id = ?"
            " AND status = 'absent' AND date BETWEEN ? AND ?",
            (staff["id"], start, end),
        ).fetchone()
    entries = [
        {
            "assignment_ref": str(row[0]),
            "date": str(row[1]),
            "shift_code": str(row[5]),
            "approved_minutes": int(row[3]),
            "hourly_cents": int(row[4]),
            "pay_cents": round_half_up_div(int(row[3]) * int(row[4]), 60),
        }
        for row in rows
    ]
    return {
        "staff_ref": str(staff["ref"]),
        "staff_name": str(staff["name"]),
        "from_date": start,
        "to_date": end,
        "entries_approved": len(entries),
        "approved_minutes": sum(int(str(e["approved_minutes"])) for e in entries),
        "pay_cents": sum(int(str(e["pay_cents"])) for e in entries),
        "absent_assignments": int(absent[0]) if absent else 0,
        "entries": entries,
    }


def _sum(store: Store, sql: str) -> int:
    row = store.query_one(sql)
    return int(str(row["n"])) if row and row["n"] is not None else 0


def _by_status(store: Store, table: str) -> dict[str, int]:
    return {
        str(row["status"]): int(str(row["n"]))
        for row in store.query(f"SELECT status, COUNT(*) AS n FROM {table} GROUP BY status")
    }


def rota_metrics(store: Store) -> dict[str, object]:
    """Aggregate rota counters for health/metrics reporting."""
    return {
        "staff_active": total(store, "staff WHERE status = 'active'"),
        "staff_inactive": total(store, "staff WHERE status = 'inactive'"),
        "shifts_active": total(store, "shifts WHERE status = 'active'"),
        "assignments_total": total(store, "rota_assignments"),
        "assignments_by_status": _by_status(store, "rota_assignments"),
        "overtime_assignments": total(store, "rota_assignments WHERE overtime = 1"),
        "entries_by_status": _by_status(store, "time_entries"),
        "leave_by_status": _by_status(store, "leave_requests"),
        "approved_minutes": _sum(
            store, "SELECT SUM(approved_minutes) AS n FROM time_entries WHERE status = 'approved'"
        ),
        "overlapping_live_assignments": _sum(
            store,
            "SELECT COUNT(*) AS n FROM rota_assignments a JOIN rota_assignments b"
            " ON a.id < b.id AND a.staff_id = b.staff_id"
            " AND a.status IN ('planned', 'worked')"
            " AND b.status IN ('planned', 'worked')"
            " AND a.starts_at < b.ends_at AND b.starts_at < a.ends_at",
        ),
        "assignments_on_approved_leave": _sum(
            store,
            "SELECT COUNT(*) AS n FROM rota_assignments a JOIN leave_requests l"
            " ON l.staff_id = a.staff_id AND l.status = 'approved'"
            " AND a.status IN ('planned', 'worked')"
            " AND substr(a.starts_at, 1, 10) <= l.to_date"
            " AND substr(a.ends_at, 1, 10) >= l.from_date"
            " AND a.ends_at > l.from_date || 'T00:00:00'",
        ),
    }


def rota_tables_present(store: Store) -> bool:
    row = store.query_one(
        "SELECT COUNT(*) AS n FROM sqlite_master WHERE type = 'table' AND name = 'staff'"
    )
    return bool(row and int(str(row["n"])))


def rota_health(store: Store) -> dict[str, object]:
    """Invariant status/detail for the top-level health report."""
    if not rota_tables_present(store):
        return {"status": "error", "detail": "rota tables not migrated; run init"}
    metrics = rota_metrics(store)
    broken = int(str(metrics["overlapping_live_assignments"])) + int(
        str(metrics["assignments_on_approved_leave"])
    )
    if broken:
        return {"status": "error", "detail": f"{broken} rota invariant violations"}
    return {
        "status": "ok",
        "detail": (
            f"{metrics['staff_active']} active staff, "
            f"{metrics['assignments_total']} assignments, "
            f"{metrics['approved_minutes']} approved minutes"
        ),
    }
