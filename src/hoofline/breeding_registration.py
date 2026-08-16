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
    new_reference,
    paged_view,
    parse_iso_date,
    ref_filter,
    require_actor,
    require_choice,
    require_money_cents,
    require_text,
    utc_now_iso,
    view_of,
    where_of,
)
from hoofline.breeding_common import meta as _meta
from hoofline.breeding_common import note_rule as _note_rule
from hoofline.breeding_common import update_row as _update_row
from hoofline.errors import ConflictError
from hoofline.horses import validate_identity
from hoofline.schema.breeding_migrations import FOAL_SEXES, REGISTRATION_STATUSES
from hoofline.store import Store

_SELECT = (
    "SELECT r.*, f.ref AS foaling_ref, "
    + labelled("h", "horse")
    + ", "
    + labelled("d", "dam")
    + ", s.ref AS sire_ref, s.name AS sire_name"
    " FROM foal_registrations r"
    " JOIN foalings f ON f.id = r.foaling_id"
    + join_horse("h", "r.horse_id")
    + join_horse("d", "r.dam_id")
    + " LEFT JOIN horses s ON s.id = r.sire_id"
)
_FROM = (
    "foal_registrations r JOIN foalings f ON f.id = r.foaling_id"
    + join_horse("h", "r.horse_id")
    + join_horse("d", "r.dam_id")
    + " LEFT JOIN horses s ON s.id = r.sire_id"
)


def registration_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "foaling_ref": row["foaling_ref"],
        **label_fields(row, "horse"),
        **label_fields(row, "dam"),
        **label_fields(row, "sire"),
        "registry": str(row["registry"]),
        "registration_number": row["registration_number"],
        "status": str(row["status"]),
        "fee_cents": int(str(row["fee_cents"])),
        "registered_on": row["registered_on"],
        "decision_note": row["decision_note"],
        **_meta(row),
    }


def _view_of(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined registration view by ref inside a transaction."""
    return view_of(conn, "foal registration", ref, _SELECT, "r", registration_view)


def register_foal(
    store: Store,
    *,
    actor: str,
    foaling_ref: str,
    name: str,
    breed: str,
    sex: str,
    colour: str,
    height_cm: int,
    registry: str,
    fee_cents: int,
) -> dict[str, object]:
    """Create the foal's horse record plus a pending registration."""
    who = require_actor(actor)
    clean_sex = require_choice(sex, "sex", FOAL_SEXES)
    clean_registry = require_text(registry, "registry", max_length=120)
    fee = require_money_cents(fee_cents, "fee_cents")
    stamp, ref, horse_ref = utc_now_iso(), new_reference("FGR"), new_reference("HRS")
    with store.transaction() as conn:
        foaling = fetch_ref(conn, "foaling", foaling_ref)
        capacity = live_foals(str(foaling["outcome"]), int(str(foaling["foal_count"])))
        taken = conn.execute(
            "SELECT COUNT(*) FROM foal_registrations WHERE foaling_id = ?"
            " AND status IN ('pending', 'registered')",
            (foaling["id"],),
        ).fetchone()[0]
        if int(taken) >= capacity:
            raise ConflictError("no live foal left to register", detail=str(foaling["ref"]))
        fields = validate_identity(
            name=name,
            breed=breed,
            sex="stallion" if clean_sex == "colt" else "mare",
            birth_date=str(foaling["foaled_on"]),
            colour=colour,
            height_cm=height_cm,
            today=date.fromisoformat(str(foaling["foaled_on"])),
        )
        cursor = conn.execute(
            "INSERT INTO horses (ref, name, breed, sex, birth_date, colour,"
            " height_cm, status, created_at, created_by, updated_at,"
            " updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, 'resident', ?, ?, ?, ?)",
            (
                horse_ref,
                fields["name"],
                fields["breed"],
                fields["sex"],
                fields["birth_date"],
                fields["colour"],
                fields["height_cm"],
                stamp,
                who,
                stamp,
                who,
            ),
        )
        sire_id = None
        if foaling["covering_id"] is not None:
            sire_id = conn.execute(
                "SELECT stallion_id FROM coverings WHERE id = ?", (foaling["covering_id"],)
            ).fetchone()[0]
        conn.execute(
            "INSERT INTO foal_registrations (ref, foaling_id, horse_id,"
            " dam_id, sire_id, registry, registration_number, status,"
            " fee_cents, registered_on, decision_note, created_at,"
            " created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, NULL, 'pending', ?, NULL, NULL,"
            " ?, ?, ?, ?)",
            (
                ref,
                foaling["id"],
                cursor.lastrowid,
                foaling["mare_id"],
                sire_id,
                clean_registry,
                fee,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        audit(
            conn,
            who,
            "breeding.foal.register",
            ref,
            {
                "foaling": foaling["ref"],
                "horse": horse_ref,
                "sex": clean_sex,
                "registry": clean_registry,
                "fee_cents": fee,
            },
            stamp,
        )
        return _view_of(conn, ref)


def confirm_registration(
    store: Store, *, actor: str, ref: str, registration_number: str, registered_on: str
) -> dict[str, object]:
    """Confirm a pending registration with its registry number."""
    who = require_actor(actor)
    number = require_text(registration_number, "registration_number", max_length=60)
    day = parse_iso_date(registered_on, "registered_on")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "foal registration", ref)
        check_transition(
            REGISTRATION_TRANSITIONS, "foal registration", str(row["status"]), "registered"
        )
        foaled_on = conn.execute(
            "SELECT foaled_on FROM foalings WHERE id = ?", (row["foaling_id"],)
        ).fetchone()[0]
        if day < str(foaled_on):
            raise ConflictError("registered_on precedes foaling", detail=day)
        clash = conn.execute(
            "SELECT ref FROM foal_registrations WHERE registry = ?"
            " AND registration_number = ? AND id != ?",
            (row["registry"], number, row["id"]),
        ).fetchone()
        if clash is not None:
            raise ConflictError("registration number already used", detail=str(clash[0]))
        _update_row(
            conn,
            "foal_registrations",
            row["id"],
            {"status": "registered", "registration_number": number, "registered_on": day},
            stamp=stamp,
            actor=who,
        )
        audit(
            conn,
            who,
            "breeding.foal.confirm",
            str(row["ref"]),
            {"registration_number": number, "registered_on": day},
            stamp,
        )
        return _view_of(conn, str(row["ref"]))


def _close_registration(
    store: Store, *, actor: str, ref: str, target: str, reason: str
) -> dict[str, object]:
    """Reject/withdraw a pending registration; reason mandatory."""
    who = require_actor(actor)
    clean_reason = _note_rule(reason, required=True, label=f"{target} registration")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "foal registration", ref)
        check_transition(REGISTRATION_TRANSITIONS, "foal registration",
                         str(row["status"]), target)
        _update_row(conn, "foal_registrations", row["id"],
                    {"status": target, "decision_note": clean_reason},
                    stamp=stamp, actor=who)
        audit(conn, who, f"breeding.foal.{target}", str(row["ref"]),
              {"reason": clean_reason}, stamp)
        return _view_of(conn, str(row["ref"]))



def reject_registration(store: Store, *, actor: str, ref: str,
                        reason: str) -> dict[str, object]:
    """Reject a pending registration; frees the capacity slot."""
    return _close_registration(store, actor=actor, ref=ref,
                               target="rejected", reason=reason)


def withdraw_registration(store: Store, *, actor: str, ref: str,
                          reason: str) -> dict[str, object]:
    """Withdraw a pending registration; frees the capacity slot."""
    return _close_registration(store, actor=actor, ref=ref,
                               target="withdrawn", reason=reason)


def get_registration(store: Store, ref: str) -> dict[str, object]:
    return get_joined(store, "foal registration", ref, _SELECT, "r",
                      registration_view)


_SORTS = {"ref": "r.ref", "horse": "h.name", "registry": "r.registry",
          "status": "r.status", "registered_on": "r.registered_on"}


def list_registrations(store: Store, *, page: Page, sort: str = "horse",
                       status: str | None = None, registry: str | None = None,
                       foaling_ref: str | None = None,
                       dam_ref: str | None = None,
                       sire_ref: str | None = None) -> dict[str, object]:
    """Paged foal registrations; exact filters, allow-list sort."""
    clauses, params = choice_filters((("r.status", status, REGISTRATION_STATUSES),))
    if registry is not None:
        clauses.append("r.registry = ?")
        params.append(require_text(registry, "registry", max_length=120))
    ref_filter(clauses, params, "f.ref", foaling_ref, "foaling ref")
    ref_filter(clauses, params, "d.ref", dam_ref, "dam ref")
    ref_filter(clauses, params, "s.ref", sire_ref, "sire ref")
    where = where_of(clauses)
    return paged_view(store, alias="r", from_where=_FROM + where, params=params,
                      page=page, sort=sort, sorts=_SORTS,
                      view=registration_view, select=_SELECT, where=where)
