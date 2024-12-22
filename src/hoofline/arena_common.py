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
from datetime import datetime, timedelta, timezone

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import utc_now_iso
from hoofline.store import audit_entry
from hoofline.validation import parse_iso_datetime, require_text, round_half_up_div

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
