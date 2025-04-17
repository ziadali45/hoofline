"""Leave requests (migration 59): annual, sick, and unpaid leave.

State machine: ``requested -> approved|declined`` and
``approved -> cancelled``. A request may not overlap the same staff
member's requested or approved leave, approving may not strand a
live assignment inside the leave window, and assigning inside
approved leave is a conflict (see rota_assignments.check_leave).
Dates are inclusive yard dates. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.rota_common import (
    LEAVE_FROM,
    LEAVE_KINDS,
    LEAVE_SELECT,
    LEAVE_STATUSES,
    LEAVE_TRANSITIONS,
    active_staff,
    audit,
    check_period,
    check_transition,
    fetch_leave,
    fetch_ref,
    leave_view,
    paged,
    total,
)
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_choice

MAX_LEAVE_DAYS = 366


def _check_overlap(conn: sqlite3.Connection, staff_id: int, start: str, end: str) -> None:
    row = conn.execute(
        "SELECT ref FROM leave_requests WHERE staff_id = ?"
        " AND status IN ('requested', 'approved')"
        " AND from_date <= ? AND to_date >= ? ORDER BY from_date LIMIT 1",
        (staff_id, end, start),
    ).fetchone()
    if row is not None:
        raise ConflictError("leave overlaps an existing request", detail=str(row[0]))


def request_leave(
    store: Store,
    *,
    actor: str,
    staff_ref: str,
    from_date: str,
    to_date: str,
    kind: str,
    reason: str | None = None,
) -> dict[str, object]:
    """Record a requested leave span for an active staff member."""
    who = require_actor(actor)
    start, end = check_period(from_date, to_date)
    clean_kind = require_choice(kind, "kind", LEAVE_KINDS)
    clean_reason = optional_text(reason, "reason")
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    if days > MAX_LEAVE_DAYS:
        raise ValidationError("leave span too long", detail=f"{days} days")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        staff = active_staff(conn, staff_ref)
        _check_overlap(conn, int(str(staff["id"])), start, end)
        ref = new_reference("LVE")
        conn.execute(
            "INSERT INTO leave_requests (ref, staff_id, from_date, to_date, kind,"
            " status, reason, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, 'requested', ?, ?, ?, ?, ?)",
            (ref, staff["id"], start, end, clean_kind, clean_reason, stamp, who, stamp, who),
        )
        audit(conn, who, "leave.request", ref, {"staff": staff["ref"], "kind": clean_kind}, stamp)
        row = fetch_leave(conn, ref)
    return leave_view(row)
