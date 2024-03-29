"""Turnout sessions: horses out to a paddock and back in.

A session belongs to one group on one yard date. ``out_at``/``in_at``
are UTC ISO timestamps whose date part must equal the yard date, and
``in_at`` must be after ``out_at`` (same yard date; overnight
turnout is two sessions). Members are snapshotted into
``turnout_session_horses`` at turnout-out, so later membership edits
never rewrite history. A horse cannot be in two overlapping
sessions: intervals are half-open ``[out_at, in_at)`` and an open
session (``in_at`` null) overlaps everything after its ``out_at``.
All checks run inside ``BEGIN IMMEDIATE`` with bound parameters.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
)
from hoofline.yard_common import (
    audit,
    fetch_one,
    get_by_id,
    insert_row,
    list_page,
    require_id,
    require_transition,
    touch,
)

SESSION_STATUSES = ("out", "in")
SESSION_TRANSITIONS: dict[str, tuple[str, ...]] = {"out": ("in",), "in": ()}


def _session_horses(conn: sqlite3.Connection, session_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT horse_id FROM turnout_session_horses WHERE session_id = ?"
        " ORDER BY horse_id",
        (session_id,),
    ).fetchall()
    return [int(row[0]) for row in rows]
