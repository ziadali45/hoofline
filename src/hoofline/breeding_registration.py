"""Foal registration: create the foal's horse record and register it.

Registering a live foal creates its horse record (colt ->
stallion, filly -> mare, born on the foaling date) and a pending
registration naming dam, sire, and registry, in one transaction.
Capacity is the live-foal count: twins register twice, a
stillborn never. See ``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.breeding_common import (
    REGISTRATION_TRANSITIONS,
    Page,
    audit,
    check_transition,
    choice_filters,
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
    update_row,
    utc_now_iso,
    view_of,
    where_of,
)
from hoofline.errors import ConflictError
from hoofline.horses import validate_identity
from hoofline.schema.breeding_migrations import FOAL_SEXES, REGISTRATION_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
    require_text,
)

_SELECT = ("SELECT r.*, f.ref AS foaling_ref, " + labelled("h", "horse")
           + ", " + labelled("d", "dam")
           + ", s.ref AS sire_ref, s.name AS sire_name"
           " FROM foal_registrations r"
           " JOIN foalings f ON f.id = r.foaling_id"
           + join_horse("h", "r.horse_id") + join_horse("d", "r.dam_id")
           + " LEFT JOIN horses s ON s.id = r.sire_id")
_FROM = ("foal_registrations r JOIN foalings f ON f.id = r.foaling_id"
         + join_horse("h", "r.horse_id") + join_horse("d", "r.dam_id")
         + " LEFT JOIN horses s ON s.id = r.sire_id")


def registration_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "foaling_ref": row["foaling_ref"], **label_fields(row, "horse"),
        **label_fields(row, "dam"), **label_fields(row, "sire"),
        "registry": str(row["registry"]),
        "registration_number": row["registration_number"],
        "status": str(row["status"]),
        "fee_cents": int(str(row["fee_cents"])),
        "registered_on": row["registered_on"],
        "decision_note": row["decision_note"], **meta(row),
    }


def _view_of(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined registration view by ref inside a transaction."""
    return view_of(conn, "foal registration", ref, _SELECT, "r",
                   registration_view)
