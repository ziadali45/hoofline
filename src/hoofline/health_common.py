"""Shared helpers for visits and health records (migrations 40-44).

Money is integer USD cents, dates are yard-local ``YYYY-MM-DD``,
timestamps are UTC ISO with ``Z``. Nothing here clamps, defaults, or
skips: invalid input raises a typed error naming the field, state
transitions outside the explicit tables raise :class:`ConflictError`
naming from/to, and every mutation runs in a ``BEGIN IMMEDIATE``
transaction with its audit entry in the same commit. ``horse_id``
and ``bill_owner_id`` are plain positive integers (no foreign key
yet; see ``docs/visits-health.md``).
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import (
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_int,
    require_text,
)

PRO_KINDS = ("farrier", "vet", "dentist", "physio")
PRO_STATUSES = ("active", "archived")
VISIT_KINDS = ("routine", "emergency", "followup")
VISIT_STATUSES = ("scheduled", "confirmed", "completed", "cancelled", "no_show")
EVENT_KINDS = ("illness", "injury", "treatment", "observation")
PROGRAMME_STATUSES = ("active", "archived")
MAX_INTERVAL_DAYS = 3650
MAX_WINDOW_DAYS = 365
MAX_DURATION_MIN = 1440

# Explicit state machine: any pair not listed is a ConflictError.
VISIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("confirmed", "cancelled", "no_show"),
    "confirmed": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
PRO_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("archived",),
    "archived": (),
}
