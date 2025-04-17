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

from hoofline.errors import ConflictError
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
