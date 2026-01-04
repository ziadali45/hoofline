"""Coverings: book a mare to a stallion, complete, or cancel.

Booking requires active profiles covering the date, both horses
at least three years old, the mare not confirmed in foal, no
other live booking for her, and room under the stallion's
season cap. The fee snapshots the stud fee unless given
explicitly. See ``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.breeding_common import (
    COVERING_TRANSITIONS,
    Page,
    audit,
    check_breeding_age,
    check_transition,
    choice_filters,
    expected_foaling_on,
    fetch_horse,
    fetch_joined,
    fetch_ref,
    get_joined,
    join_horse,
    label_fields,
    labelled,
    meta,
    new_reference,
    note_rule,
    paged_view,
    ref_filter,
    require_active_profile,
    update_row,
    utc_now_iso,
    where_of,
)
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.breeding_migrations import COVERING_METHODS, COVERING_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
    require_text,
)

_SELECT = ("SELECT c.*, " + labelled("m", "mare") + ", " + labelled("s", "stallion")
           + " FROM coverings c" + join_horse("m", "c.mare_id")
           + join_horse("s", "c.stallion_id"))
_FROM = ("coverings c" + join_horse("m", "c.mare_id")
         + join_horse("s", "c.stallion_id"))


def covering_view(row: dict[str, object]) -> dict[str, object]:
    covering_on = str(row["covering_on"])
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        **label_fields(row, "mare"), **label_fields(row, "stallion"),
        "method": str(row["method"]), "status": str(row["status"]),
        "covering_on": covering_on,
        "expected_foaling_on": expected_foaling_on(covering_on)
        if row["status"] == "completed" else None,
        "fee_cents": int(str(row["fee_cents"])), "notes": row["notes"],
        "cancel_reason": row["cancel_reason"], **meta(row),
    }


def _view_of(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined covering view by ref inside a transaction."""
    return covering_view(fetch_joined(conn, "covering", ref, _SELECT, "c"))


def _mare_in_foal(conn: sqlite3.Connection, mare_id: object) -> bool:
    """Latest check says in foal and no foaling closed it yet."""
    row = conn.execute(
        "SELECT p.result FROM pregnancy_checks p"
        " JOIN coverings c ON c.id = p.covering_id"
        " WHERE p.mare_id = ? AND NOT EXISTS"
        " (SELECT 1 FROM foalings f WHERE f.covering_id = c.id)"
        " ORDER BY p.checked_on DESC, p.id DESC LIMIT 1",
        (mare_id,)).fetchone()
    return row is not None and row[0] == "in_foal"
