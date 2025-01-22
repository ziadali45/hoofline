"""Rota assignments (migration 57): dated staff/shift pairings.

Assigning re-checks, inside one ``BEGIN IMMEDIATE`` transaction:
staff and shift are active, no half-open overlap with a live
(planned/worked) assignment, at least 11 hours of rest either side,
no overlap with approved leave, and the ISO-week cap in hundredths
of an hour unless explicit overtime with a reason is recorded.
The assignment snapshots window, minutes, break, and hourly rate.
See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.rota_common import (
    ASSIGNMENT_SELECT,
    ASSIGNMENT_STATUSES,
    ASSIGNMENT_FROM,
    ASSIGNMENT_TRANSITIONS,
    REST_MINUTES,
    active_staff,
    assignment_view,
    assignment_window,
    audit,
    check_transition,
    fetch_assignment,
    fetch_ref,
    fetch_shift,
    local_iso,
    paged,
    total,
    week_bounds,
)
from hoofline.store import Store
from hoofline.validation import optional_text, parse_iso_date, require_actor, require_choice

_LIVE = "status IN ('planned', 'worked')"
