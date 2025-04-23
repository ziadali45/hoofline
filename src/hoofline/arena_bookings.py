"""Arena bookings (migration 51): hold, confirm, complete, cancel.

Booking runs in one ``BEGIN IMMEDIATE`` transaction that re-checks
arena status, owner, capacity, rate, and half-open overlap across
bookings, blocks, and linked lessons before inserting, so
concurrent bookings cannot double-book an arena. The hourly rate,
fee, and tax are snapshots in USD cents. A hold expires 48 hours
after creation unless confirmed; ``sweep_holds`` materializes the
expiry. Terminal bookings stay queryable and are never deleted.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from hoofline.arena_common import (
    BOOKING_PURPOSES,
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    HOLD_HOURS,
    MAX_RIDERS,
    active_arena,
    audit,
    check_arena_free,
    check_capacity,
    check_transition,
    clean_interval,
    fee_cents,
    fetch_rate,
    fetch_ref,
    format_stamp,
    meta,
    paged,
    parse_stamp,
    stamp,
    tax_cents,
    total,
    usable_owner,
)
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_int,
    require_text,
)

_SELECT = (
    "SELECT b.*, a.ref AS arena_ref, a.name AS arena_name,"
    " a.capacity_horses AS arena_capacity, o.ref AS owner_ref,"
    " s.ref AS series_ref FROM arena_bookings b"
    " JOIN arenas a ON a.id = b.arena_id"
    " JOIN owners o ON o.id = b.owner_id"
    " LEFT JOIN booking_series s ON s.id = b.series_id"
)
