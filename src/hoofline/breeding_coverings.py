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
    view_of,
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
    return view_of(conn, "covering", ref, _SELECT, "c", covering_view)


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


def book_covering(store: Store, *, actor: str, mare_ref: str,
                  stallion_ref: str, covering_on: str, method: str,
                  fee_cents: int | None = None,
                  notes: str | None = None) -> dict[str, object]:
    """Book one covering; fee snapshots the stud fee by default."""
    who = require_actor(actor)
    clean_method = require_choice(method, "method", COVERING_METHODS)
    day = parse_iso_date(covering_on, "covering_on")
    fee = None if fee_cents is None else require_money_cents(fee_cents, "fee_cents")
    clean_notes = None if notes is None else require_text(notes, "notes")
    stamp, ref = utc_now_iso(), new_reference("COV")
    with store.transaction() as conn:
        mare, stallion = fetch_horse(conn, mare_ref), fetch_horse(conn, stallion_ref)
        if mare["id"] == stallion["id"]:
            raise ConflictError("mare and stallion must differ", detail=mare_ref)
        require_active_profile(conn, mare, "mare", day)
        profile = require_active_profile(conn, stallion, "stallion", day)
        check_breeding_age(mare, day)
        check_breeding_age(stallion, day)
        if _mare_in_foal(conn, mare["id"]):
            raise ConflictError("mare is confirmed in foal", detail=mare_ref)
        _check_bookable(conn, mare, stallion, profile, day, clean_method)
        amount = int(str(profile["stud_fee_cents"])) if fee is None else fee
        conn.execute(
            "INSERT INTO coverings (ref, mare_id, stallion_id, method, status,"
            " covering_on, fee_cents, notes, cancel_reason, created_at,"
            " created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, 'booked', ?, ?, ?, NULL, ?, ?, ?, ?)",
            (ref, mare["id"], stallion["id"], clean_method, day, amount,
             clean_notes, stamp, who, stamp, who))
        audit(conn, who, "breeding.covering.book", ref,
              {"mare": mare["ref"], "stallion": stallion["ref"],
               "method": clean_method, "covering_on": day,
               "fee_cents": amount}, stamp)
        return _view_of(conn, ref)


def _check_bookable(conn: sqlite3.Connection, mare: dict[str, object],
                    stallion: dict[str, object], profile: dict[str, object],
                    day: str, method: str) -> None:
    """One live booking per mare, no duplicate pair/day, cap room.

    The season cap counts booked plus completed coverings whose
    covering date falls in the same calendar year as ``day``.
    """
    live = conn.execute(
        "SELECT ref FROM coverings WHERE mare_id = ? AND status = 'booked'",
        (mare["id"],)).fetchone()
    if live is not None:
        raise ConflictError("mare already has a booked covering",
                            detail=str(live[0]))
    duplicate = _duplicate_covering(conn, mare["id"], stallion["id"], day, method)
    if duplicate is not None:
        raise ConflictError("covering already recorded for this pair and day",
                            detail=duplicate)
    cap = profile["season_cap"]
    if cap is not None:
        used = conn.execute(
            "SELECT COUNT(*) FROM coverings WHERE stallion_id = ?"
            " AND status IN ('booked', 'completed')"
            " AND substr(covering_on, 1, 4) = ?",
            (stallion["id"], day[:4])).fetchone()[0]
        if int(used) >= int(str(cap)):
            raise ConflictError("stallion season cap reached",
                                detail=str(profile["ref"]))


def complete_covering(store: Store, *, actor: str, ref: str,
                      covering_on: str | None = None) -> dict[str, object]:
    """Mark a booked covering done, optionally on the actual day.

    A corrected date re-checks the duplicate pair/day rule and
    both horses' minimum age on the actual day.
    """
    who = require_actor(actor)
    day = parse_iso_date(covering_on, "covering_on") \
        if covering_on is not None else None
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "covering", ref)
        check_transition(COVERING_TRANSITIONS, "covering",
                         str(row["status"]), "completed")
        actual = day or str(row["covering_on"])
        if actual != row["covering_on"]:
            clash = _duplicate_covering(conn, row["mare_id"], row["stallion_id"],
                                        actual, row["method"], row["id"])
            if clash is not None:
                raise ConflictError("covering already recorded for this pair and day",
                                    detail=clash)
            for horse_id in (row["mare_id"], row["stallion_id"]):
                horse = dict(conn.execute("SELECT * FROM horses WHERE id = ?",
                                          (horse_id,)).fetchone())
                check_breeding_age(horse, actual)
        update_row(conn, "coverings", row["id"],
                   {"status": "completed", "covering_on": actual},
                   stamp=stamp, actor=who)
        audit(conn, who, "breeding.covering.complete", str(row["ref"]),
              {"covering_on": actual,
               "expected_foaling_on": expected_foaling_on(actual)}, stamp)
        return _view_of(conn, str(row["ref"]))



def cancel_covering(store: Store, *, actor: str, ref: str,
                    reason: str) -> dict[str, object]:
    """Cancel a booked covering; the reason is mandatory."""
    who = require_actor(actor)
    clean_reason = note_rule(reason, required=True, label="cancelled covering")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "covering", ref)
        check_transition(COVERING_TRANSITIONS, "covering",
                         str(row["status"]), "cancelled")
        update_row(conn, "coverings", row["id"],
                   {"status": "cancelled", "cancel_reason": clean_reason},
                   stamp=stamp, actor=who)
        audit(conn, who, "breeding.covering.cancel", str(row["ref"]),
              {"reason": clean_reason}, stamp)
        return _view_of(conn, str(row["ref"]))



def _duplicate_covering(conn: sqlite3.Connection, mare_id: object,
                        stallion_id: object, day: str, method: object,
                        exclude_id: object = None) -> str | None:
    """Ref of a live covering for the same pair/day/method, if any."""
    row = conn.execute(
        "SELECT ref FROM coverings WHERE mare_id = ? AND stallion_id = ?"
        " AND covering_on = ? AND method = ? AND status != 'cancelled'"
        " AND (? IS NULL OR id != ?)",
        (mare_id, stallion_id, day, method, exclude_id, exclude_id)).fetchone()
    return str(row[0]) if row else None


def get_covering(store: Store, ref: str) -> dict[str, object]:
    return get_joined(store, "covering", ref, _SELECT, "c", covering_view)


_SORTS = {"ref": "c.ref", "covering_on": "c.covering_on", "mare": "m.name",
          "stallion": "s.name", "status": "c.status", "fee_cents": "c.fee_cents"}


def list_coverings(store: Store, *, page: Page, sort: str = "covering_on",
                   status: str | None = None, method: str | None = None,
                   mare_ref: str | None = None, stallion_ref: str | None = None,
                   from_on: str | None = None,
                   to_on: str | None = None) -> dict[str, object]:
    """Paged coverings; exact filters and an inclusive date window."""
    clauses, params = choice_filters(
        (("c.status", status, COVERING_STATUSES),
         ("c.method", method, COVERING_METHODS)))
    ref_filter(clauses, params, "m.ref", mare_ref, "mare ref")
    ref_filter(clauses, params, "s.ref", stallion_ref, "stallion ref")
    start = parse_iso_date(from_on, "from_on") if from_on is not None else None
    end = parse_iso_date(to_on, "to_on") if to_on is not None else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to_on must not precede from_on", detail=end)
    if start is not None:
        clauses.append("c.covering_on >= ?")
        params.append(start)
    if end is not None:
        clauses.append("c.covering_on <= ?")
        params.append(end)
    where = where_of(clauses)
    return paged_view(store, alias="c", from_where=_FROM + where, params=params,
                      page=page, sort=sort, sorts=_SORTS, view=covering_view,
                      select=_SELECT, where=where)
