"""Shared helpers for arena bookings (migrations 50-54, group 9).

Money is integer USD cents, tax is integer basis points, and every
mutation runs in a ``BEGIN IMMEDIATE`` transaction with its audit
entry in the same commit. Overlap is half-open ``[starts_at,
ends_at)`` across bookings, blocks, and lessons linked to the
arena: touching endpoints never conflict. Capacity is advisory for
schooling and a hard cap for lesson, clinic, and event purposes.
See ``docs/arena.md``.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import (
    check_transition,
    format_stamp,
    meta,
    paged,
    parse_stamp,
    stamp,
    total,
)
from hoofline.store import audit_entry
from hoofline.validation import parse_iso_date, parse_iso_datetime, round_half_up_div
from hoofline.validation import require_actor as require_actor
from hoofline.validation import require_choice as require_choice
from hoofline.validation import require_int as require_int
from hoofline.validation import require_money_cents as require_money_cents
from hoofline.validation import require_text as require_text

__all__ = ["check_transition", "format_stamp", "meta", "paged", "parse_stamp", "stamp", "total"]

ARENA_SURFACES = ("sand", "grass", "woodchip", "all_weather")
ARENA_STATUSES = ("active", "maintenance", "retired")
BOOKING_PURPOSES = ("lesson", "schooling", "clinic", "event")
BOOKING_STATUSES = ("held", "confirmed", "completed", "cancelled", "expired")
BLOCK_KINDS = ("maintenance", "event", "closure")
BLOCK_STATUSES = ("active", "cancelled")
SERIES_STATUSES = ("active", "cancelled")
HARD_CAPACITY_PURPOSES = ("lesson", "clinic", "event")
LIVE_BOOKING_STATUSES = ("held", "confirmed", "completed")

# Explicit state machines: any pair not listed is a ConflictError.
ARENA_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("maintenance", "retired"),
    "maintenance": ("active", "retired"),
    "retired": (),
}
BOOKING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "held": ("confirmed", "cancelled", "expired"),
    "confirmed": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
    "expired": (),
}
BLOCK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("cancelled",),
    "cancelled": (),
}
SERIES_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("cancelled",),
    "cancelled": (),
}

MIN_DURATION_MIN, MAX_DURATION_MIN = 15, 720
MAX_BLOCK_MIN = 10080
MAX_CAPACITY, MAX_RIDERS = 100, 200
HOLD_HOURS = 48
MAX_SERIES_OCCURRENCES = 260


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_id: str,
    detail: dict[str, object],
    at_stamp: str,
) -> None:
    audit_entry(conn, actor, action, "arena", entity_id, detail, at_stamp)


def add_minutes(starts_at: str, minutes: int) -> str:
    return format_stamp(parse_stamp(starts_at, "starts_at") + timedelta(minutes=minutes))


def fee_cents(hourly_cents: int, minutes: int) -> int:
    """``round_half_up(hourly_cents * minutes / 60)`` in USD cents."""
    return round_half_up_div(hourly_cents * minutes, 60)


def tax_cents(fee: int, tax_bp: int) -> int:
    return round_half_up_div(fee * tax_bp, 10000)


_TABLES = {
    "arena": "arenas",
    "owner": "owners",
    "booking": "arena_bookings",
    "block": "arena_blocks",
    "series": "booking_series",
}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, f"{entity} ref", max_length=20)
    row = conn.execute(f"SELECT * FROM {_TABLES[entity]} WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=cleaned)
    return dict(row)


def active_arena(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    arena = fetch_ref(conn, "arena", ref)
    if arena["status"] != "active":
        raise ConflictError(f"arena is {arena['status']}", detail=str(arena["ref"]))
    return arena


def usable_owner(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    owner = fetch_ref(conn, "owner", ref)
    if owner["status"] == "archived":
        raise ConflictError("archived owner cannot book an arena", detail=str(owner["ref"]))
    return owner


def fetch_rate(conn: sqlite3.Connection, arena_id: int, purpose: str) -> dict[str, object]:
    row = conn.execute(
        "SELECT * FROM arena_rates WHERE arena_id = ? AND purpose = ?",
        (arena_id, purpose),
    ).fetchone()
    if row is None:
        raise NotFoundError("arena rate not set for purpose", detail=purpose)
    return dict(row)


def clean_interval(
    starts_at: str, ends_at: str, *, max_minutes: int = MAX_DURATION_MIN
) -> tuple[str, str, int]:
    """Normalized half-open interval; whole minutes within bounds."""
    starts = parse_iso_datetime(starts_at, "starts_at")
    ends = parse_iso_datetime(ends_at, "ends_at")
    seconds = (parse_stamp(ends, "ends_at") - parse_stamp(starts, "starts_at")).total_seconds()
    if seconds <= 0:
        raise ValidationError("ends_at must be after starts_at", detail=f"{starts}..{ends}")
    if seconds % 60:
        raise ValidationError("interval must be whole minutes", detail=f"{seconds} seconds")
    minutes = int(seconds // 60)
    if minutes < MIN_DURATION_MIN or minutes > max_minutes:
        raise ValidationError(
            "duration out of range",
            detail=f"{minutes} minutes, allowed {MIN_DURATION_MIN}-{max_minutes}",
        )
    return starts, ends, minutes


def check_capacity(arena: dict[str, object], purpose: str, riders_count: int) -> bool:
    """True when over capacity; hard purposes conflict instead.

    Schooling over capacity is advisory: the booking is accepted and
    its view carries ``capacity_warning``. Lesson, clinic, and event
    bookings may never exceed ``capacity_horses``.
    """
    capacity = int(str(arena["capacity_horses"]))
    if riders_count <= capacity:
        return False
    if purpose in HARD_CAPACITY_PURPOSES:
        raise ConflictError(
            "riders exceed arena capacity",
            detail=f"{riders_count} > {capacity} for {purpose}",
        )
    return True


_OVERLAP = "starts_at < ? AND ends_at > ?"


def arena_conflict(
    conn: sqlite3.Connection,
    arena_id: int,
    starts: str,
    ends: str,
    *,
    exclude_booking_id: int = 0,
    exclude_block_id: int = 0,
    exclude_lesson_id: int = 0,
) -> str | None:
    """First live booking/block/lesson overlapping, as ``kind:ref``."""
    row = conn.execute(
        "SELECT 'booking:' || ref FROM arena_bookings WHERE arena_id = ?"
        " AND id != ? AND status IN ('held', 'confirmed', 'completed')"
        f" AND {_OVERLAP}"
        " UNION ALL SELECT 'block:' || ref FROM arena_blocks"
        " WHERE arena_id = ? AND id != ? AND status = 'active'"
        f" AND {_OVERLAP}"
        " UNION ALL SELECT 'lesson:' || l.ref FROM lessons l"
        " JOIN lesson_arena la ON la.lesson_id = l.id"
        " WHERE la.arena_id = ? AND l.id != ?"
        " AND l.status IN ('booked', 'completed')"
        " AND l.starts_at < ? AND l.ends_at > ? LIMIT 1",
        (
            arena_id,
            exclude_booking_id,
            ends,
            starts,
            arena_id,
            exclude_block_id,
            ends,
            starts,
            arena_id,
            exclude_lesson_id,
            ends,
            starts,
        ),
    ).fetchone()
    return str(row[0]) if row is not None else None


def check_arena_free(
    conn: sqlite3.Connection, arena_id: int, starts: str, ends: str, **exclude: int
) -> None:
    conflict = arena_conflict(conn, arena_id, starts, ends, **exclude)
    if conflict is not None:
        raise ConflictError("arena is already in use then", detail=conflict)


def arena_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "name": str(row["name"]),
        "surface": str(row["surface"]),
        "indoor": bool(int(str(row["indoor"]))),
        "capacity_horses": int(str(row["capacity_horses"])),
        "status": str(row["status"]),
        **meta(row),
    }


def rate_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "arena_ref": str(row["arena_ref"]),
        "arena_name": str(row["arena_name"]),
        "purpose": str(row["purpose"]),
        "hourly_cents": int(str(row["hourly_cents"])),
        "tax_bp": int(str(row["tax_bp"])),
        **meta(row),
    }


def occurrence_dates(weekday: int, from_date: str, to_date: str) -> list[date]:
    """Every ``weekday`` (Monday 0) in the inclusive date range."""
    start = date.fromisoformat(parse_iso_date(from_date, "from_date"))
    end = date.fromisoformat(parse_iso_date(to_date, "to_date"))
    if end < start:
        raise ValidationError("to_date is before from_date", detail=f"{start}..{end}")
    current = start + timedelta(days=(weekday - start.weekday()) % 7)
    dates: list[date] = []
    while current <= end:
        dates.append(current)
        current += timedelta(days=7)
    if not dates:
        raise ValidationError("series range contains no such weekday", detail=f"weekday {weekday}")
    if len(dates) > MAX_SERIES_OCCURRENCES:
        raise ValidationError(
            "series has too many occurrences", detail=f"{len(dates)} > {MAX_SERIES_OCCURRENCES}"
        )
    return dates


_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def clean_start_time(value: str) -> str:
    cleaned = require_text(value, "start_time", max_length=5)
    if not _TIME.match(cleaned):
        raise ValidationError("start_time must be HH:MM (UTC)", detail=cleaned)
    return cleaned
