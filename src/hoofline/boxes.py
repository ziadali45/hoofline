"""Boxes (stables) and horse-to-box assignments.

Stored box status is ``available | maintenance | retired``;
``occupied`` is derived from an assignment covering a given date, so
future and past assignments never corrupt the stored state. The
design state machine reads: available -> occupied (derived) ->
available, available -> maintenance -> available, available ->
retired (terminal). Assignments are half-open ``[from_date, to_date)``
with ``to_date`` null meaning open-ended; touching ranges do not
conflict. Overlap is checked for both the box and the horse inside
one ``BEGIN IMMEDIATE`` transaction. ``horse_id`` is a plain integer
(see :mod:`hoofline.yard_common`); isolation boxes require the caller
to assert the horse's isolation flag explicitly.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone

from hoofline.errors import ConflictError
from hoofline.records import Page, new_reference
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)
from hoofline.yard_common import (
    audit,
    fetch_by_ref,
    fetch_one,
    list_page,
    meta_values,
    require_horse_id,
    require_id,
    require_transition,
    touch,
)

BOX_KINDS = ("standard", "foaling", "isolation")
BOX_STATUSES = ("available", "maintenance", "retired")
BOX_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "available": ("maintenance", "retired"),
    "maintenance": ("available",),
    "retired": (),
}
MIN_SIZE_X10, MAX_SIZE_X10 = 50, 1000
