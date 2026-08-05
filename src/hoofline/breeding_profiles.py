"""Breeding profiles: enrol mares/stallions, status, fee, window.

One profile per horse, role pinned to the horse's sex (geldings
cannot enrol). Only stallions carry a stud fee (USD cents) and a
per-season covering cap. Resting/retired profiles require a note
and take no new coverings; retiring is refused while a booked
covering still involves the horse. See ``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.breeding_common import (
    PROFILE_TRANSITIONS,
    Page,
    audit,
    check_horse_breedable,
    check_transition,
    choice_filters,
    fetch_horse,
    fetch_ref,
    get_joined,
    join_horse,
    label_fields,
    labelled,
    new_reference,
    paged_view,
    parse_iso_date,
    profile_for_horse,
    ref_filter,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    update_row,
    utc_now_iso,
    view_of,
    where_of,
)
from hoofline.breeding_common import meta as _meta
from hoofline.breeding_common import note_rule as _note_rule
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.breeding_migrations import PROFILE_ROLES, PROFILE_STATUSES
from hoofline.store import Store

_SELECT = (
    "SELECT p.*, "
    + labelled("h", "horse")
    + " FROM breeding_profiles p"
    + join_horse("h", "p.horse_id")
)


def profile_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        **label_fields(row, "horse"),
        "role": str(row["role"]),
        "status": str(row["status"]),
        "stud_fee_cents": int(str(row["stud_fee_cents"])),
        "season_cap": row["season_cap"],
        "available_from": row["available_from"],
        "available_to": row["available_to"],
        "status_note": row["status_note"],
        **_meta(row),
    }


def _view_of(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined profile view by ref inside a transaction."""
    return view_of(conn, "breeding profile", ref, _SELECT, "p", profile_view)


def _window(available_from: str | None, available_to: str | None) -> tuple[str | None, str | None]:
    """Validated availability window; end must not precede start."""
    start = parse_iso_date(available_from, "available_from") if available_from is not None else None
    end = parse_iso_date(available_to, "available_to") if available_to is not None else None
    if start is not None and end is not None and end < start:
        raise ValidationError("available_to must not precede available_from", detail=end)
    return start, end


def _stallion_terms(
    role: str, stud_fee_cents: int, season_cap: int | None
) -> tuple[int, int | None]:
    """Fee/cap are stallion-only; a mare carrying either refuses."""
    fee = require_money_cents(stud_fee_cents, "stud_fee_cents")
    cap = (
        None
        if season_cap is None
        else require_int(season_cap, "season_cap", minimum=1, maximum=500)
    )
    if role == "mare" and (fee or cap is not None):
        raise ConflictError("mares carry no stud fee or season cap")
    return fee, cap


def add_profile(
    store: Store,
    *,
    actor: str,
    horse_ref: str,
    role: str,
    stud_fee_cents: int = 0,
    season_cap: int | None = None,
    available_from: str | None = None,
    available_to: str | None = None,
) -> dict[str, object]:
    """Enrol one mare/stallion as an active breeding profile.

    The role must match the horse's sex, the horse must not be
    expected/deceased, and a second profile for the same horse is
    a conflict naming the existing ref.
    """
    who = require_actor(actor)
    clean_role = require_choice(role, "role", PROFILE_ROLES)
    fee, cap = _stallion_terms(clean_role, stud_fee_cents, season_cap)
    start, end = _window(available_from, available_to)
    stamp, ref = utc_now_iso(), new_reference("BPR")
    with store.transaction() as conn:
        horse = fetch_horse(conn, horse_ref)
        check_horse_breedable(horse, clean_role)
        existing = profile_for_horse(conn, horse["id"])
        if existing is not None:
            raise ConflictError("horse already has a breeding profile", detail=str(existing["ref"]))
        conn.execute(
            "INSERT INTO breeding_profiles (ref, horse_id, role, status,"
            " stud_fee_cents, season_cap, available_from, available_to,"
            " status_note, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 'active', ?, ?, ?, ?, NULL, ?, ?, ?, ?)",
            (ref, horse["id"], clean_role, fee, cap, start, end, stamp, who, stamp, who),
        )
        audit(
            conn,
            who,
            "breeding.profile.add",
            ref,
            {"horse": horse["ref"], "role": clean_role, "stud_fee_cents": fee, "season_cap": cap},
            stamp,
        )
        return _view_of(conn, ref)


def get_profile(store: Store, ref: str) -> dict[str, object]:
    return get_joined(store, "breeding profile", ref, _SELECT, "p", profile_view)


_SORTS = {
    "ref": "p.ref",
    "horse": "h.name",
    "role": "p.role",
    "status": "p.status",
    "stud_fee_cents": "p.stud_fee_cents",
    "available_from": "p.available_from",
}


def list_profiles(
    store: Store,
    *,
    page: Page,
    sort: str = "horse",
    role: str | None = None,
    status: str | None = None,
    horse_ref: str | None = None,
    available_on: str | None = None,
) -> dict[str, object]:
    """Paged profiles; exact filters, allow-list sort, bound params.

    ``available_on`` keeps active profiles whose window contains
    the day (open-ended windows count as containing it).
    """
    clauses, params = choice_filters(
        (("p.role", role, PROFILE_ROLES), ("p.status", status, PROFILE_STATUSES))
    )
    ref_filter(clauses, params, "h.ref", horse_ref, "horse ref")
    if available_on is not None:
        day = parse_iso_date(available_on, "available_on")
        clauses.append(
            "p.status = 'active'"
            " AND (p.available_from IS NULL OR p.available_from <= ?)"
            " AND (p.available_to IS NULL OR p.available_to >= ?)"
        )
        params += [day, day]
    where = where_of(clauses)
    return paged_view(
        store,
        alias="p",
        from_where="breeding_profiles p" + join_horse("h", "p.horse_id") + where,
        params=params,
        page=page,
        sort=sort,
        sorts=_SORTS,
        view=profile_view,
        select=_SELECT,
        where=where,
    )


def set_profile_status(
    store: Store, *, actor: str, ref: str, status: str, note: str | None = None
) -> dict[str, object]:
    """Move active/resting/retired; non-active requires a note.

    Retiring is refused while a booked covering still involves
    the horse as mare or stallion: cancel or complete it first.
    """
    who = require_actor(actor)
    target = require_choice(status, "status", PROFILE_STATUSES)
    clean_note = _note_rule(note, required=target != "active", label="resting/retired profile")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "breeding profile", ref)
        check_transition(PROFILE_TRANSITIONS, "breeding profile", str(row["status"]), target)
        if target == "retired":
            booked = conn.execute(
                "SELECT COUNT(*) FROM coverings WHERE status = 'booked'"
                " AND (mare_id = ? OR stallion_id = ?)",
                (row["horse_id"], row["horse_id"]),
            ).fetchone()[0]
            if booked:
                raise ConflictError("profile has a booked covering", detail=str(row["ref"]))
        update_row(
            conn,
            "breeding_profiles",
            row["id"],
            {"status": target, "status_note": clean_note},
            stamp=stamp,
            actor=who,
        )
        audit(
            conn,
            who,
            "breeding.profile.status",
            str(row["ref"]),
            {"from": row["status"], "to": target, "note": clean_note},
            stamp,
        )
        return _view_of(conn, str(row["ref"]))


def set_profile_terms(
    store: Store,
    *,
    actor: str,
    ref: str,
    stud_fee_cents: int,
    season_cap: int | None,
    available_from: str | None,
    available_to: str | None,
) -> dict[str, object]:
    """Replace fee/cap/window wholesale; omitted means cleared.

    A retired profile's terms are frozen. Existing coverings keep
    the fee they snapshotted; only future bookings see new terms.
    """
    who = require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "breeding profile", ref)
        if row["status"] == "retired":
            raise ConflictError("retired profile terms are frozen", detail=str(row["ref"]))
        fee, cap = _stallion_terms(str(row["role"]), stud_fee_cents, season_cap)
        start, end = _window(available_from, available_to)
        update_row(
            conn,
            "breeding_profiles",
            row["id"],
            {
                "stud_fee_cents": fee,
                "season_cap": cap,
                "available_from": start,
                "available_to": end,
            },
            stamp=stamp,
            actor=who,
        )
        audit(
            conn,
            who,
            "breeding.profile.terms",
            str(row["ref"]),
            {
                "stud_fee_cents": fee,
                "season_cap": cap,
                "available_from": start,
                "available_to": end,
            },
            stamp,
        )
        return _view_of(conn, str(row["ref"]))
