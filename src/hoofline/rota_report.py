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
            "assignment_ref": str(row[0]), "date": str(row[1]), "shift_code": str(row[5]),
            "approved_minutes": int(row[3]), "hourly_cents": int(row[4]),
            "pay_cents": round_half_up_div(int(row[3]) * int(row[4]), 60),
        }
        for row in rows
    ]
    return {
        "staff_ref": str(staff["ref"]), "staff_name": str(staff["name"]),
        "from_date": start, "to_date": end,
        "entries_approved": len(entries),
        "approved_minutes": sum(int(str(e["approved_minutes"])) for e in entries),
        "pay_cents": sum(int(str(e["pay_cents"])) for e in entries),
        "absent_assignments": int(absent[0]) if absent else 0,
        "entries": entries,
    }
