"""Lessons (migrations 47-48): booking, riders, lifecycle.

Booking runs in one ``BEGIN IMMEDIATE`` transaction that re-checks
rider capacity, instructor/horse overlap (half-open), and package
credit before inserting, so concurrent bookings cannot oversell.
Terminal lessons are immutable except notes.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import (
    CANCEL_REFUND_HOURS,
    LESSON_STATUSES,
    LESSON_TRANSITIONS,
    active_instructor,
    audit,
    check_horse_free,
    check_instructor_free,
    check_transition,
    ends_at,
    fetch_ref,
    fetch_type,
    meta,
    paged,
    parse_stamp,
    stamp,
    total,
    usable_horse,
    usable_owner,
)
from hoofline.lesson_packages import refund_credit, reserve_credit
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.stock import round_half_up_div
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_text,
)

RiderInput = tuple[str, str, str | None]

_SELECT = (
    "SELECT l.*, t.code AS type_code, i.ref AS instructor_ref, i.name AS instructor_name,"
    " h.ref AS horse_ref, p.ref AS package_ref FROM lessons l"
    " JOIN lesson_types t ON t.id = l.type_id"
    " JOIN instructors i ON i.id = l.instructor_id"
    " LEFT JOIN horses h ON h.id = l.horse_id"
    " LEFT JOIN lesson_packages p ON p.id = l.package_id"
)
