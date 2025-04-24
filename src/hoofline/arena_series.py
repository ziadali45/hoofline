"""Weekly booking series (migration 53).

A series materializes individual confirmed bookings on one weekday
(Monday is 0) at a UTC ``HH:MM`` start time between ``from_date``
and ``to_date`` inclusive. Creation is atomic: without
``skip_conflicts`` any overlap rolls the whole series back; with
it, conflicting dates are skipped and each one is reported with
its conflict, never silently. Cancelling a series cancels its
held/confirmed bookings and keeps completed history.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from hoofline.arena_bookings import booking_row, booking_view, insert_booking
from hoofline.arena_common import (
    BOOKING_PURPOSES,
    MAX_DURATION_MIN,
    MAX_RIDERS,
    MAX_SERIES_OCCURRENCES,
    MIN_DURATION_MIN,
    SERIES_STATUSES,
    SERIES_TRANSITIONS,
    active_arena,
    add_minutes,
    arena_conflict,
    audit,
    check_capacity,
    check_transition,
    fetch_rate,
    fetch_ref,
    meta,
    paged,
    stamp,
    total,
    usable_owner,
)
from hoofline.errors import NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)

_SELECT = (
    "SELECT s.*, a.ref AS arena_ref, a.name AS arena_name, o.ref AS owner_ref"
    " FROM booking_series s JOIN arenas a ON a.id = s.arena_id"
    " JOIN owners o ON o.id = s.owner_id"
)
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
