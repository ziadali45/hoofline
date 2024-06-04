"""Paddocks: turnout fields with a hard horse capacity.

State machine: ``open -> resting -> open``, ``open|resting ->
retired`` (terminal). A resting paddock takes no new turnout groups
and no new turnout sessions; existing groups stay recorded.
Retiring is blocked while an active turnout group still points at
the paddock. Capacity is enforced where horses join a group (see
:mod:`hoofline.turnout`), inside ``BEGIN IMMEDIATE``.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.records import Page, new_reference
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int, require_text
from hoofline.yard_common import (
    audit,
    fetch_by_ref,
    fetch_one,
    get_by_id,
    insert_row,
    list_page,
    require_id,
    require_transition,
    touch,
)

PADDOCK_SURFACES = ("grass", "sand", "woodchip", "all_weather")
PADDOCK_STATUSES = ("open", "resting", "retired")
PADDOCK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("resting", "retired"),
    "resting": ("open", "retired"),
    "retired": (),
}
MIN_AREA_M2, MAX_AREA_M2 = 100, 1_000_000
MIN_CAPACITY, MAX_CAPACITY = 1, 100
