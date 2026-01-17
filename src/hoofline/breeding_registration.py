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


def register_foal(store: Store, *, actor: str, foaling_ref: str, name: str,
                  breed: str, sex: str, colour: str, height_cm: int,
                  registry: str, fee_cents: int) -> dict[str, object]:
    """Create the foal's horse record plus a pending registration."""
    who = require_actor(actor)
    clean_sex = require_choice(sex, "sex", FOAL_SEXES)
    clean_registry = require_text(registry, "registry", max_length=120)
    fee = require_money_cents(fee_cents, "fee_cents")
    stamp, ref, horse_ref = utc_now_iso(), new_reference("FGR"), new_reference("HRS")
    with store.transaction() as conn:
        foaling = fetch_ref(conn, "foaling", foaling_ref)
        capacity = live_foals(str(foaling["outcome"]),
                              int(str(foaling["foal_count"])))
        taken = conn.execute(
            "SELECT COUNT(*) FROM foal_registrations WHERE foaling_id = ?"
            " AND status IN ('pending', 'registered')",
            (foaling["id"],)).fetchone()[0]
        if int(taken) >= capacity:
            raise ConflictError("no live foal left to register",
                                detail=str(foaling["ref"]))
        fields = validate_identity(
            name=name, breed=breed,
            sex="stallion" if clean_sex == "colt" else "mare",
            birth_date=str(foaling["foaled_on"]), colour=colour,
            height_cm=height_cm,
            today=date.fromisoformat(str(foaling["foaled_on"])))
        cursor = conn.execute(
            "INSERT INTO horses (ref, name, breed, sex, birth_date, colour,"
            " height_cm, status, created_at, created_by, updated_at,"
            " updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, 'resident', ?, ?, ?, ?)",
            (horse_ref, fields["name"], fields["breed"], fields["sex"],
             fields["birth_date"], fields["colour"], fields["height_cm"],
             stamp, who, stamp, who))
        sire_id = None
        if foaling["covering_id"] is not None:
            sire_id = conn.execute(
                "SELECT stallion_id FROM coverings WHERE id = ?",
                (foaling["covering_id"],)).fetchone()[0]
        conn.execute(
            "INSERT INTO foal_registrations (ref, foaling_id, horse_id,"
            " dam_id, sire_id, registry, registration_number, status,"
            " fee_cents, registered_on, decision_note, created_at,"
            " created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, NULL, 'pending', ?, NULL, NULL,"
            " ?, ?, ?, ?)",
            (ref, foaling["id"], cursor.lastrowid, foaling["mare_id"],
             sire_id, clean_registry, fee, stamp, who, stamp, who))
        audit(conn, who, "breeding.foal.register", ref,
              {"foaling": foaling["ref"], "horse": horse_ref,
               "sex": clean_sex, "registry": clean_registry,
               "fee_cents": fee}, stamp)
        return _view_of(conn, ref)
