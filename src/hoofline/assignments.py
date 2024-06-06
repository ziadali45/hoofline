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


def _overlap(
    conn: sqlite3.Connection,
    column: str,
    value: int,
    from_date: str,
    to_date: str | None,
    *,
    exclude_id: int | None = None,
) -> int | None:
    """Id of an assignment overlapping ``[from_date, to_date)``.

    Half-open: an existing range ending exactly at ``from_date`` (or
    starting exactly at ``to_date``) does not conflict. ``column`` is
    an internal constant (``box_id`` or ``horse_id``).
    """
    row = conn.execute(
        f"SELECT id FROM box_assignments WHERE {column} = ?"
        " AND (? IS NULL OR from_date < ?)"
        " AND (to_date IS NULL OR ? < to_date)"
        " AND (? IS NULL OR id != ?) LIMIT 1",
        (value, to_date, to_date, from_date, exclude_id, exclude_id),
    ).fetchone()
    return int(row[0]) if row is not None else None


def _check_dates(from_date: str, to_date: str | None) -> tuple[str, str | None]:
    start = parse_iso_date(from_date, "from_date")
    end = parse_iso_date(to_date, "to_date") if to_date is not None else None
    if end is not None and end <= start:
        raise ValidationError("to_date must be after from_date", detail=f"{start}..{end}")
    return start, end
