"""Pregnancy checks: append-only results against a covering.

A check needs a completed covering and a method-appropriate
minimum days since covering (ultrasound 12, palpation 30, blood
45, urine 90). ``in_foal`` pins expected foaling at covering +
340 days; ``lost``/``not_in_foal`` after ``in_foal`` closes the
pregnancy, and no check may follow a recorded foaling for the
covering. Checks are never edited or deleted. See
``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.breeding_common import (
    CHECK_MIN_DAYS,
    Page,
    audit,
    choice_filters,
    days_between,
    expected_foaling_on,
    fetch_ref,
    get_joined,
    join_horse,
    label_fields,
    labelled,
    meta,
    new_reference,
    paged_view,
    ref_filter,
    utc_now_iso,
    view_of,
    where_of,
)
from hoofline.errors import ConflictError
from hoofline.schema.breeding_migrations import CHECK_METHODS, CHECK_RESULTS
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
)

_SELECT = ("SELECT p.*, c.ref AS covering_ref, " + labelled("m", "mare")
           + " FROM pregnancy_checks p JOIN coverings c ON c.id = p.covering_id"
           + join_horse("m", "p.mare_id"))
_FROM = ("pregnancy_checks p JOIN coverings c ON c.id = p.covering_id"
         + join_horse("m", "p.mare_id"))


def check_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "covering_ref": row["covering_ref"], **label_fields(row, "mare"),
        "checked_on": str(row["checked_on"]), "method": str(row["method"]),
        "result": str(row["result"]),
        "expected_foaling_on": row["expected_foaling_on"],
        "next_check_on": row["next_check_on"], "note": row["note"],
        **meta(row),
    }


def _view_of(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined pregnancy-check view by ref inside a transaction."""
    return view_of(conn, "pregnancy check", ref, _SELECT, "p", check_view)


def _latest_result(conn: sqlite3.Connection, covering_id: object) -> str | None:
    """Most recent check result for a covering, if any."""
    row = conn.execute(
        "SELECT result FROM pregnancy_checks WHERE covering_id = ?"
        " ORDER BY checked_on DESC, id DESC LIMIT 1",
        (covering_id,)).fetchone()
    return str(row[0]) if row else None
