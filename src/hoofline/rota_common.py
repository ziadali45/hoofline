"""Shared helpers for staff rotas (migrations 55-59, group 10).

Money is integer USD cents. Shift wall times are yard-local
``HH:MM``; an assignment snapshots its local start/end window, paid
minutes (gross minus break, overnight wrapping +24h), break, and
hourly rate. Weekly caps compare in hundredths: assigned minutes
times 100 against ``max_hours_week_x100 * 60``, so a 37.5-hour cap
never rounds. Rest between assignments is at least 11 hours and
overlap checks are half-open ``[start, end)``. Every mutation runs
in a ``BEGIN IMMEDIATE`` transaction with its audit entry in the
same commit. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, time, timedelta

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import check_transition, paged, total, type_code
from hoofline.store import Store, audit_entry
from hoofline.validation import parse_iso_date, parse_iso_datetime, require_text

__all__ = [
    "ASSIGNMENT_STATUSES",
    "ASSIGNMENT_TRANSITIONS",
    "ENTRY_STATUSES",
    "LEAVE_KINDS",
    "LEAVE_STATUSES",
    "LEAVE_TRANSITIONS",
    "REST_MINUTES",
    "STAFF_ROLES",
    "STAFF_STATUSES",
    "STAFF_TRANSITIONS",
    "check_transition",
    "paged",
    "total",
    "type_code",
]

STAFF_ROLES = ("groom", "instructor", "manager", "yard_hand")
STAFF_STATUSES = ("active", "inactive")
ASSIGNMENT_STATUSES = ("planned", "worked", "absent", "swapped")
ENTRY_STATUSES = ("open", "closed", "approved")
LEAVE_KINDS = ("annual", "sick", "unpaid")
LEAVE_STATUSES = ("requested", "approved", "declined", "cancelled")
