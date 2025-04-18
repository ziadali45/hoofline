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
from hoofline.store import audit_entry
from hoofline.validation import (
    parse_iso_date,
    parse_iso_datetime,
    require_text,
    round_half_up_div,
)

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


def assignment_window(day: str, shift: dict[str, object]) -> tuple[datetime, datetime, int]:
    """Local ``(starts_at, ends_at, paid_minutes)`` for one date+shift."""
    cleaned = parse_iso_date(day, "date")
    base = date.fromisoformat(cleaned)
    starts_t = parse_time(str(shift["starts_time"]), "starts_time")
    ends_t = parse_time(str(shift["ends_time"]), "ends_time")
    overnight = bool(int(str(shift["overnight"])))
    minutes = shift_minutes(starts_t, ends_t, int(str(shift["break_min"])), overnight)
    starts = datetime.combine(base, starts_t)
    ends = datetime.combine(base + timedelta(days=1 if overnight else 0), ends_t)
    return starts, ends, minutes


def local_iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def week_bounds(day: str) -> tuple[str, str]:
    """Monday..Sunday ISO dates of the week containing ``day``."""
    base = date.fromisoformat(parse_iso_date(day, "date"))
    monday = base - timedelta(days=base.weekday())
    return monday.isoformat(), (monday + timedelta(days=6)).isoformat()


def parse_clock(value: str, field: str) -> datetime:
    """UTC clock timestamp at whole-minute precision, exactly."""
    cleaned = parse_iso_datetime(value, field)
    moment = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    if moment.second or moment.microsecond:
        raise ValidationError(f"{field} must be whole minutes", detail=cleaned)
    return moment


def check_period(from_date: str, to_date: str) -> tuple[str, str]:
    start = parse_iso_date(from_date, "from_date")
    end = parse_iso_date(to_date, "to_date")
    if end < start:
        raise ValidationError("to_date is before from_date", detail=f"{start}..{end}")
    return start, end


def parse_time(value: str, field: str) -> time:
    """Strict yard-local ``HH:MM`` wall time; no seconds, no 24:00."""
    cleaned = require_text(value, field, max_length=5)
    match = _TIME.match(cleaned)
    if match is None:
        raise ValidationError(f"{field} must be HH:MM", detail=cleaned)
    return time(int(match.group(1)), int(match.group(2)))


def shift_minutes(starts: time, ends: time, break_min: int, overnight: bool) -> int:
    """Paid minutes: gross window minus break, overnight wraps +24h.

    The ``overnight`` flag is explicit and must agree with the wall
    times: a non-overnight shift ends after it starts, an overnight
    shift ends at or before its start on the following day.
    """
    start_min = starts.hour * 60 + starts.minute
    end_min = ends.hour * 60 + ends.minute
    if overnight:
        if end_min > start_min:
            raise ValidationError("overnight shift must end at or before its start time")
        gross = end_min + 24 * 60 - start_min
    else:
        if end_min <= start_min:
            raise ValidationError("shift must end after it starts, or set overnight")
        gross = end_min - start_min
    paid = gross - break_min
    if paid < 1 or paid > MAX_SHIFT_MINUTES:
        raise ValidationError(
            "paid shift minutes out of range", detail=f"{paid} not in 1..{MAX_SHIFT_MINUTES}"
        )
    return paid


def shift_view(row: dict[str, object]) -> dict[str, object]:
    starts = parse_time(str(row["starts_time"]), "starts_time")
    ends = parse_time(str(row["ends_time"]), "ends_time")
    return {
        "id": int(str(row["id"])),
        "code": str(row["code"]),
        "name": str(row["name"]),
        "starts_time": str(row["starts_time"]),
        "ends_time": str(row["ends_time"]),
        "break_min": int(str(row["break_min"])),
        "overnight": bool(int(str(row["overnight"]))),
        "minutes": shift_minutes(
            starts, ends, int(str(row["break_min"])), bool(int(str(row["overnight"])))
        ),
        "status": str(row["status"]),
        **meta(row),
    }


def assignment_view(row: dict[str, object]) -> dict[str, object]:
    """Assignment with joined staff/shift labels when present."""
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "staff_id": int(str(row["staff_id"])),
        "staff_ref": row.get("staff_ref"),
        "staff_name": row.get("staff_name"),
        "shift_id": int(str(row["shift_id"])),
        "shift_code": row.get("shift_code"),
        "date": str(row["date"]),
        "starts_at": str(row["starts_at"]),
        "ends_at": str(row["ends_at"]),
        "minutes": int(str(row["minutes"])),
        "break_min": int(str(row["break_min"])),
        "hourly_cents": int(str(row["hourly_cents"])),
        "status": str(row["status"]),
        "overtime": bool(int(str(row["overtime"]))),
        "overtime_reason": row["overtime_reason"],
        "swapped_from_id": row["swapped_from_id"],
        "swap_reason": row["swap_reason"],
        "absent_reason": row["absent_reason"],
        **meta(row),
    }


def leave_view(row: dict[str, object]) -> dict[str, object]:
    days = (
        date.fromisoformat(str(row["to_date"])) - date.fromisoformat(str(row["from_date"]))
    ).days + 1
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "staff_id": int(str(row["staff_id"])),
        "staff_ref": row.get("staff_ref"),
        "staff_name": row.get("staff_name"),
        "from_date": str(row["from_date"]),
        "to_date": str(row["to_date"]),
        "days": days,
        "kind": str(row["kind"]),
        "status": str(row["status"]),
        "reason": row["reason"],
        "decided_by": row["decided_by"],
        "decided_at": row["decided_at"],
        "cancel_reason": row["cancel_reason"],
        **meta(row),
    }


def entry_view(row: dict[str, object]) -> dict[str, object]:
    elapsed = None
    if row["clock_out"] is not None:
        start = parse_clock(str(row["clock_in"]), "clock_in")
        end = parse_clock(str(row["clock_out"]), "clock_out")
        elapsed = int((end - start).total_seconds()) // 60
    return {
        "id": int(str(row["id"])),
        "assignment_id": int(str(row["assignment_id"])),
        "assignment_ref": row.get("assignment_ref"),
        "staff_ref": row.get("staff_ref"),
        "clock_in": str(row["clock_in"]),
        "clock_out": row["clock_out"],
        "elapsed_minutes": elapsed,
        "status": str(row["status"]),
        "approved_minutes": row["approved_minutes"],
        "approved_by": row["approved_by"],
        "approved_at": row["approved_at"],
        "hourly_cents": int(str(row["hourly_cents"])),
        "pay_cents": (
            round_half_up_div(
                int(str(row["approved_minutes"])) * int(str(row["hourly_cents"])), 60
            )
            if row["approved_minutes"] is not None
            else None
        ),
        **meta(row),
    }


ASSIGNMENT_SELECT = (
    "SELECT a.*, s.ref AS staff_ref, s.name AS staff_name, sh.code AS shift_code"
)
ASSIGNMENT_FROM = (
    "rota_assignments a JOIN staff s ON s.id = a.staff_id"
    " JOIN shifts sh ON sh.id = a.shift_id"
)
LEAVE_SELECT = "SELECT l.*, s.ref AS staff_ref, s.name AS staff_name"
LEAVE_FROM = "leave_requests l JOIN staff s ON s.id = l.staff_id"
ENTRY_SELECT = (
    "SELECT e.*, a.ref AS assignment_ref, s.ref AS staff_ref"
)
ENTRY_FROM = (
    "time_entries e JOIN rota_assignments a ON a.id = e.assignment_id"
    " JOIN staff s ON s.id = a.staff_id"
)


def fetch_joined(
    conn: sqlite3.Connection, select: str, from_where: str, ref_column: str, entity: str, ref: str
) -> dict[str, object]:
    """One joined row by reference, or a typed NotFoundError."""
    cleaned = require_text(ref, f"{entity} ref", max_length=20)
    row = conn.execute(f"{select} FROM {from_where} WHERE {ref_column} = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=cleaned)
    return dict(row)


def fetch_assignment(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    return fetch_joined(conn, ASSIGNMENT_SELECT, ASSIGNMENT_FROM, "a.ref", "assignment", ref)


def fetch_leave(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    return fetch_joined(conn, LEAVE_SELECT, LEAVE_FROM, "l.ref", "leave", ref)


def fetch_entry(conn: sqlite3.Connection, assignment_ref: str) -> dict[str, object]:
    return fetch_joined(conn, ENTRY_SELECT, ENTRY_FROM, "a.ref", "time entry", assignment_ref)
