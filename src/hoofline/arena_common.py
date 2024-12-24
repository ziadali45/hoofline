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

import sqlite3
from datetime import timedelta

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import check_transition, format_stamp, meta, paged, parse_stamp
from hoofline.lesson_common import stamp, total
from hoofline.store import audit_entry
from hoofline.validation import parse_iso_datetime, require_text, round_half_up_div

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
    stamp: str,
) -> None:
    audit_entry(conn, actor, action, "arena", entity_id, detail, stamp)


def add_minutes(starts_at: str, minutes: int) -> str:
    return format_stamp(parse_stamp(starts_at, "starts_at") + timedelta(minutes=minutes))


def fee_cents(hourly_cents: int, minutes: int) -> int:
    """``round_half_up(hourly_cents * minutes / 60)`` in USD cents."""
    return round_half_up_div(hourly_cents * minutes, 60)


def tax_cents(fee: int, tax_bp: int) -> int:
    return round_half_up_div(fee * tax_bp, 10000)
