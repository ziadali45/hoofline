"""Arena booking list, timetable, metrics, and health invariants.

The timetable merges live bookings, active blocks, and linked
lessons overlapping one UTC date, ordered by start. Metrics count
overlapping live use and hard-capacity violations as invariants:
either one makes the arena health check an error, and holds past
their 48h expiry awaiting a sweep make it a warning.
"""

from __future__ import annotations

from datetime import date, timedelta

from hoofline.arena_bookings import booking_view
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

_BOOKING_FROM = (
    "arena_bookings b JOIN arenas a ON a.id = b.arena_id"
    " JOIN owners o ON o.id = b.owner_id"
    " LEFT JOIN booking_series s ON s.id = b.series_id"
)
_BOOKING_SELECT = (
    "SELECT b.*, a.ref AS arena_ref, a.name AS arena_name,"
    " a.capacity_horses AS arena_capacity, o.ref AS owner_ref, s.ref AS series_ref"
)
_SORTS = {"starts_at": "b.starts_at", "status": "b.status", "fee_cents": "b.fee_cents"}
