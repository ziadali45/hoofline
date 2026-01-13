"""Foalings: outcome, foal count, and assistance per mare.

A foaling may link the completed covering that caused it (one
per covering, gestation 300-400 days for a carried foal) or
stand alone. Twins are ``foal_count`` 2; ``mixed`` is one live,
one not. Complications are mandatory unless live with at most
assisted help. See ``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.breeding_common import (
    GESTATION_MAX_DAYS,
    GESTATION_MIN_DAYS,
    Page,
    audit,
    check_breeding_age,
    choice_filters,
    days_between,
    fetch_horse,
    fetch_ref,
    get_joined,
    join_horse,
    label_fields,
    labelled,
    live_foals,
    meta,
    new_reference,
    note_rule,
    paged_view,
    ref_filter,
    utc_now_iso,
    view_of,
    where_of,
)
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.breeding_migrations import ASSISTANCE_KINDS, FOALING_OUTCOMES
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)

_SELECT = ("SELECT f.*, c.ref AS covering_ref, c.covering_on AS covering_on, "
           + labelled("m", "mare")
           + ", (SELECT COUNT(*) FROM foal_registrations r"
           " WHERE r.foaling_id = f.id"
           " AND r.status IN ('pending', 'registered')) AS registered_count"
           " FROM foalings f LEFT JOIN coverings c ON c.id = f.covering_id"
           + join_horse("m", "f.mare_id"))
_FROM = ("foalings f LEFT JOIN coverings c ON c.id = f.covering_id"
         + join_horse("m", "f.mare_id"))


def foaling_view(row: dict[str, object]) -> dict[str, object]:
    outcome, count = str(row["outcome"]), int(str(row["foal_count"]))
    covering_on = row.get("covering_on")
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        **label_fields(row, "mare"), "covering_ref": row.get("covering_ref"),
        "foaled_on": str(row["foaled_on"]), "outcome": outcome,
        "foal_count": count, "live_foals": live_foals(outcome, count),
        "assistance": str(row["assistance"]),
        "attendant": str(row["attendant"]),
        "complications": row["complications"],
        "gestation_days": days_between(str(covering_on), str(row["foaled_on"]))
        if covering_on is not None else None,
        "registered_count": int(str(row.get("registered_count") or 0)),
        **meta(row),
    }


def _view_of(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined foaling view by ref inside a transaction."""
    return view_of(conn, "foaling", ref, _SELECT, "f", foaling_view)
