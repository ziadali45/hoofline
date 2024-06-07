"""Shared helpers for lessons & instructors (migrations 45-49, group 8).

Money is integer USD cents, tax is integer basis points, and every
mutation runs in a ``BEGIN IMMEDIATE`` transaction with its audit
entry in the same commit. Lesson price/tax/duration are snapshots
taken at booking: later type changes never rewrite a booked lesson.
A package credit is reserved (``credits_used`` incremented) at
booking, finalized as consumed on completion/no-show, refunded on
a cancellation at least 24h before start, and forfeited inside
24h unless waived with a reason. See ``docs/lessons.md``.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.stock import round_half_up_div
from hoofline.store import Store, append_audit
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)

INSTRUCTOR_STATUSES = ("active", "inactive")
LESSON_STATUSES = ("booked", "completed", "cancelled", "no_show")
CREDIT_STATES = ("none", "reserved", "consumed", "refunded", "forfeited")

# Explicit state machines: any pair not listed is a ConflictError.
INSTRUCTOR_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("inactive",),
    "inactive": ("active",),
}
LESSON_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "booked": ("completed", "cancelled", "no_show"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}

MIN_DURATION_MIN, MAX_DURATION_MIN = 5, 480
MAX_RIDERS_LIMIT = 50
MAX_CREDITS = 1000
CANCEL_REFUND_HOURS = 24
_CODE = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,30}$")
