"""Rota assignments (migration 57): dated staff/shift pairings.

Assigning re-checks, inside one ``BEGIN IMMEDIATE`` transaction:
staff and shift are active, no half-open overlap with a live
(planned/worked) assignment, at least 11 hours of rest either side,
no overlap with approved leave, and the ISO-week cap in hundredths
of an hour unless explicit overtime with a reason is recorded.
The assignment snapshots window, minutes, break, and hourly rate.
See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.rota_common import (
    ASSIGNMENT_FROM,
    ASSIGNMENT_SELECT,
    ASSIGNMENT_STATUSES,
    REST_MINUTES,
    active_staff,
    assignment_window,
    audit,
    fetch_assignment,
    fetch_ref,
    fetch_shift,
    local_iso,
    paged,
    total,
    week_bounds,
    where_clauses,
)
from hoofline.rota_views import assignment_view
from hoofline.store import Store
from hoofline.validation import optional_text, parse_iso_date, require_actor, require_choice

_LIVE = "status IN ('planned', 'worked')"


def check_window(
    conn: sqlite3.Connection,
    staff_id: int,
    starts: datetime,
    ends: datetime,
    *,
    exclude_id: int = 0,
) -> None:
    """Overlap (half-open) and 11-hour rest against live assignments."""
    rows = conn.execute(
        f"SELECT ref, starts_at, ends_at FROM rota_assignments"
        f" WHERE staff_id = ? AND id != ? AND {_LIVE} ORDER BY starts_at",
        (staff_id, exclude_id),
    ).fetchall()
    for row in rows:
        other_start = datetime.fromisoformat(str(row[1]))
        other_end = datetime.fromisoformat(str(row[2]))
        if starts < other_end and other_start < ends:
            raise ConflictError("assignment overlaps an existing assignment", detail=str(row[0]))
        gap = (
            (starts - other_end) if starts >= other_end else (other_start - ends)
        ).total_seconds() // 60
        if gap < REST_MINUTES:
            raise ConflictError(
                "less than 11 hours rest between assignments",
                detail=f"{row[0]}: {int(gap)} minutes rest",
            )


def check_leave(conn: sqlite3.Connection, staff_id: int, starts: datetime, ends: datetime) -> None:
    """No assignment window may intersect approved leave dates."""
    rows = conn.execute(
        "SELECT ref, from_date, to_date FROM leave_requests"
        " WHERE staff_id = ? AND status = 'approved' ORDER BY from_date",
        (staff_id,),
    ).fetchall()
    for row in rows:
        first = date.fromisoformat(str(row[1]))
        leave_start = datetime.combine(first, datetime.min.time())
        leave_end = leave_start + timedelta(days=(date.fromisoformat(str(row[2])) - first).days + 1)
        if starts < leave_end and leave_start < ends:
            raise ConflictError("assignment overlaps approved leave", detail=str(row[0]))


def weekly_minutes(
    conn: sqlite3.Connection, staff_id: int, day: str, *, exclude_id: int = 0
) -> int:
    """Live assigned minutes in the Monday-Sunday week of ``day``."""
    monday, sunday = week_bounds(day)
    row = conn.execute(
        f"SELECT COALESCE(SUM(minutes), 0) FROM rota_assignments"
        f" WHERE staff_id = ? AND id != ? AND {_LIVE} AND date BETWEEN ? AND ?",
        (staff_id, exclude_id, monday, sunday),
    ).fetchone()
    return int(row[0])


def overtime_decision(
    staff: dict[str, object],
    current_minutes: int,
    new_minutes: int,
    overtime: bool,
    reason: str | None,
) -> tuple[bool, str | None]:
    """Weekly cap in hundredths; overtime is explicit or rejected."""
    if not isinstance(overtime, bool):
        raise ValidationError("overtime must be a boolean", detail=repr(overtime))
    clean_reason = optional_text(reason, "overtime_reason")
    cap_x100 = int(str(staff["max_hours_week_x100"])) * 60
    over = (current_minutes + new_minutes) * 100 > cap_x100
    if over and not overtime:
        raise ConflictError(
            "weekly hours cap exceeded; pass overtime with a reason",
            detail=f"{current_minutes + new_minutes} minutes in week",
        )
    if overtime and not over:
        raise ValidationError("overtime flag set but weekly cap is not exceeded")
    if overtime and clean_reason is None:
        raise ValidationError("overtime requires a reason")
    if clean_reason is not None and not overtime:
        raise ValidationError("overtime reason without the overtime flag")
    return overtime, clean_reason


def validate_assignment(
    conn: sqlite3.Connection,
    staff: dict[str, object],
    shift: dict[str, object],
    day: str,
    overtime: bool,
    reason: str | None,
    *,
    exclude_id: int = 0,
) -> tuple[datetime, datetime, int, bool, str | None]:
    """All assignment rules for one staff/shift/date, in one place."""
    if shift["status"] != "active":
        raise ConflictError("shift is not active", detail=str(shift["code"]))
    starts, ends, minutes = assignment_window(day, shift)
    staff_id = int(str(staff["id"]))
    check_window(conn, staff_id, starts, ends, exclude_id=exclude_id)
    check_leave(conn, staff_id, starts, ends)
    current = weekly_minutes(conn, staff_id, day, exclude_id=exclude_id)
    flag, clean_reason = overtime_decision(staff, current, minutes, overtime, reason)
    return starts, ends, minutes, flag, clean_reason


def insert_assignment(
    conn: sqlite3.Connection,
    *,
    staff: dict[str, object],
    shift: dict[str, object],
    day: str,
    window: tuple[datetime, datetime, int, bool, str | None],
    actor: str,
    stamp: str,
    swapped_from_id: int | None = None,
    swap_reason: str | None = None,
) -> str:
    """Insert one planned assignment with snapshots; returns its ref."""
    starts, ends, minutes, flag, reason = window
    ref = new_reference("ROT")
    conn.execute(
        "INSERT INTO rota_assignments (ref, staff_id, shift_id, date, starts_at,"
        " ends_at, minutes, break_min, hourly_cents, status, overtime,"
        " overtime_reason, swapped_from_id, swap_reason, created_at, created_by,"
        " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned',"
        " ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ref,
            staff["id"],
            shift["id"],
            day,
            local_iso(starts),
            local_iso(ends),
            minutes,
            shift["break_min"],
            staff["hourly_cents"],
            int(flag),
            reason,
            swapped_from_id,
            swap_reason,
            stamp,
            actor,
            stamp,
            actor,
        ),
    )
    return ref


def assign_staff(
    store: Store,
    *,
    actor: str,
    staff_ref: str,
    shift_code: str,
    date: str,
    overtime: bool = False,
    overtime_reason: str | None = None,
) -> dict[str, object]:
    """Assign one staff member to one shift on one yard date."""
    who = require_actor(actor)
    day = parse_iso_date(date, "date")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        staff = active_staff(conn, staff_ref)
        shift = fetch_shift(conn, shift_code)
        window = validate_assignment(conn, staff, shift, day, overtime, overtime_reason)
        ref = insert_assignment(
            conn, staff=staff, shift=shift, day=day, window=window, actor=who, stamp=stamp
        )
        audit(
            conn,
            who,
            "rota.assign",
            ref,
            {"staff": staff["ref"], "shift": shift["code"], "date": day},
            stamp,
        )
        row = fetch_assignment(conn, ref)
    return assignment_view(row)


def get_assignment(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return assignment_view(fetch_assignment(conn, ref))


_SORTS = {"date": "a.starts_at", "ref": "a.ref", "status": "a.status"}


def list_assignments(
    store: Store,
    *,
    page: Page,
    sort: str = "date",
    staff_ref: str | None = None,
    status: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, object]:
    """Paged assignments; exact filters, allow-list sort."""
    where, params = where_clauses(
        [
            ("s.ref = ?", staff_ref),
            (
                "a.status = ?",
                require_choice(status, "status", ASSIGNMENT_STATUSES)
                if status is not None
                else None,
            ),
            ("a.date >= ?", parse_iso_date(from_date, "from_date") if from_date else None),
            ("a.date <= ?", parse_iso_date(to_date, "to_date") if to_date else None),
        ]
    )
    rows = paged(
        store,
        select=ASSIGNMENT_SELECT,
        from_where=f"{ASSIGNMENT_FROM}{where}",
        params=params,
        order="a.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, f"{ASSIGNMENT_FROM}{where}", params)
    return page_of([assignment_view(row) for row in rows], count, page)


def rota_week(store: Store, *, staff_ref: str, date: str) -> dict[str, object]:
    """One staff member's Monday-Sunday rota with cap arithmetic."""
    monday, sunday = week_bounds(date)
    with store.transaction() as conn:
        staff = fetch_ref(conn, "staff", staff_ref)
        rows = conn.execute(
            f"{ASSIGNMENT_SELECT} FROM {ASSIGNMENT_FROM}"
            " WHERE a.staff_id = ? AND a.date BETWEEN ? AND ?"
            " ORDER BY a.starts_at, a.id",
            (staff["id"], monday, sunday),
        ).fetchall()
        live = weekly_minutes(conn, int(str(staff["id"])), monday)
    assignments = [assignment_view(dict(row)) for row in rows]
    cap_x100 = int(str(staff["max_hours_week_x100"])) * 60
    return {
        "staff_ref": str(staff["ref"]),
        "staff_name": str(staff["name"]),
        "week_start": monday,
        "week_end": sunday,
        "max_hours_week_x100": int(str(staff["max_hours_week_x100"])),
        "assigned_minutes": live,
        "cap_minutes_x100": cap_x100,
        "remaining_minutes_x100": cap_x100 - live * 100,
        "overtime_assignments": sum(1 for item in assignments if item["overtime"]),
        "assignments": assignments,
    }
