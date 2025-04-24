"""Arena booking list, timetable, metrics, and health invariants.

The timetable merges live bookings, active blocks, and linked
lessons overlapping one UTC date, ordered by start. Metrics count
overlapping live use and hard-capacity violations as invariants:
either one makes the arena health check an error, and holds past
their 48h expiry awaiting a sweep make it a warning.
"""

from __future__ import annotations

from datetime import date, timedelta

from hoofline.arena_bookings import BOOKING_FROM, BOOKING_SELECT, booking_view
from hoofline.arena_common import (
    BOOKING_PURPOSES,
    BOOKING_STATUSES,
    fetch_ref,
    paged,
    stamp,
    total,
)
from hoofline.records import Page, page_of, require_sort
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_choice, require_text

_SORTS = {"starts_at": "b.starts_at", "status": "b.status", "fee_cents": "b.fee_cents"}
