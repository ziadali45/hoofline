"""Horse-to-box assignments: half-open ranges, overlap both ways.

Assignments are ``[from_date, to_date)`` with ``to_date`` null
meaning open-ended; touching ranges do not conflict. One horse per
box and one box per horse are checked inside ``BEGIN IMMEDIATE``.
Isolation boxes require the caller to assert the horse's isolation
flag (``horse_id`` is a plain integer; see
:mod:`hoofline.yard_common`). Assignment state: ``active -> ended``.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_choice
from hoofline.yard_common import (
    audit,
    fetch_one,
    insert_row,
    list_page,
    require_horse_id,
    require_id,
    require_transition,
    touch,
)

ASSIGNMENT_STATUSES = ("active", "ended")
