"""Shared helpers for staff rotas (migrations 55-59, group 10).

Money is integer USD cents. Shift wall times are yard-local
``HH:MM``; an assignment snapshots its local start/end window, paid
minutes (gross minus break, overnight wrapping +24h), break, and
hourly rate. Weekly caps compare in hundredths: assigned minutes
times 100 against ``max_hours_week_x100 * 60``, so a 37.5-hour cap
never rounds. Rest between assignments is at least 11 hours and
overlap checks are half-open ``[start, end)``. Every mutation runs
in a ``BEGIN IMMEDIATE`` transaction with its audit entry in the
same commit. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, time, timedelta

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import check_transition, paged, total, type_code
from hoofline.store import Store, audit_entry
from hoofline.validation import parse_iso_date, parse_iso_datetime, require_text

__all__ = [
    "ASSIGNMENT_STATUSES",
    "ASSIGNMENT_TRANSITIONS",
    "ENTRY_STATUSES",
    "LEAVE_KINDS",
    "LEAVE_STATUSES",
    "LEAVE_TRANSITIONS",
    "REST_MINUTES",
    "STAFF_ROLES",
    "STAFF_STATUSES",
    "STAFF_TRANSITIONS",
    "check_transition",
    "paged",
    "total",
    "type_code",
]

STAFF_ROLES = ("groom", "instructor", "manager", "yard_hand")
STAFF_STATUSES = ("active", "inactive")
ASSIGNMENT_STATUSES = ("planned", "worked", "absent", "swapped")
ENTRY_STATUSES = ("open", "closed", "approved")
LEAVE_KINDS = ("annual", "sick", "unpaid")
LEAVE_STATUSES = ("requested", "approved", "declined", "cancelled")

# Explicit state machines: any pair not listed is a ConflictError.
STAFF_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("inactive",),
    "inactive": ("active",),
}
ASSIGNMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("worked", "absent", "swapped"),
    "worked": (),
    "absent": (),
    "swapped": (),
}
LEAVE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("approved", "declined"),
    "approved": ("cancelled",),
    "declined": (),
    "cancelled": (),
}

REST_MINUTES = 11 * 60
MAX_SHIFT_MINUTES = 960
MAX_BREAK_MINUTES = 240
MAX_WEEK_HOURS_X100 = 16800
_TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_id: str,
    detail: dict[str, object],
    stamp: str,
) -> None:
    audit_entry(conn, actor, action, "rota", entity_id, detail, stamp)


_TABLES = {"staff": "staff", "assignment": "rota_assignments", "leave": "leave_requests"}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, f"{entity} ref", max_length=20)
    row = conn.execute(f"SELECT * FROM {_TABLES[entity]} WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=cleaned)
    return dict(row)


def fetch_shift(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    cleaned = type_code(code)
    row = conn.execute("SELECT * FROM shifts WHERE code = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("shift not found", detail=cleaned)
    return dict(row)


def active_staff(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    staff = fetch_ref(conn, "staff", ref)
    if staff["status"] != "active":
        raise ConflictError("staff member is not active", detail=str(staff["ref"]))
    return staff


def meta(row: dict[str, object]) -> dict[str, object]:
    return {key: str(row[key]) for key in ("created_at", "created_by", "updated_at", "updated_by")}


def staff_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "name": str(row["name"]),
        "role": str(row["role"]),
        "hourly_cents": int(str(row["hourly_cents"])),
        "max_hours_week_x100": int(str(row["max_hours_week_x100"])),
        "status": str(row["status"]),
        **meta(row),
    }
