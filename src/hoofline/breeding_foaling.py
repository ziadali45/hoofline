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
    window_clauses,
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


def record_foaling(store: Store, *, actor: str, mare_ref: str,
                   covering_ref: str | None, foaled_on: str, outcome: str,
                   foal_count: int, assistance: str, attendant: str,
                   complications: str | None = None) -> dict[str, object]:
    """Record one foaling, linked to its covering when known."""
    who = require_actor(actor)
    clean_outcome = require_choice(outcome, "outcome", FOALING_OUTCOMES)
    clean_assistance = require_choice(assistance, "assistance", ASSISTANCE_KINDS)
    count = require_int(foal_count, "foal_count", minimum=1, maximum=2)
    if clean_outcome == "mixed" and count != 2:
        raise ValidationError("mixed outcome needs foal_count 2", detail=str(count))
    day = parse_iso_date(foaled_on, "foaled_on")
    clean_attendant = require_text(attendant, "attendant", max_length=120)
    needs_note = not (clean_outcome == "live"
                      and clean_assistance in ("unassisted", "assisted"))
    clean_complications = note_rule(complications, required=needs_note,
                                    label="complicated foaling")
    stamp, ref = utc_now_iso(), new_reference("FOL")
    with store.transaction() as conn:
        mare = fetch_horse(conn, mare_ref)
        if mare["sex"] != "mare":
            raise ConflictError("only a mare can foal", detail=mare_ref)
        check_breeding_age(mare, day)
        covering = _linked_covering(conn, mare, covering_ref, day, clean_outcome)
        conn.execute(
            "INSERT INTO foalings (ref, mare_id, covering_id, foaled_on,"
            " outcome, foal_count, assistance, attendant, complications,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ref, mare["id"], covering["id"] if covering else None, day,
             clean_outcome, count, clean_assistance, clean_attendant,
             clean_complications, stamp, who, stamp, who))
        audit(conn, who, "breeding.foaling.record", ref,
              {"mare": mare["ref"],
               "covering": covering["ref"] if covering else None,
               "outcome": clean_outcome, "foal_count": count,
               "live_foals": live_foals(clean_outcome, count),
               "foaled_on": day}, stamp)
        return _view_of(conn, ref)


def _linked_covering(conn: sqlite3.Connection, mare: dict[str, object],
                     covering_ref: str | None, day: str,
                     outcome: str) -> dict[str, object] | None:
    """Validate the optional covering link and gestation length.

    The covering must be this mare's, completed, and not already
    foaled. A carried foal (any outcome but ``aborted``) needs
    300-400 days; an abortion only needs to follow the covering.
    """
    if covering_ref is None:
        return None
    covering = fetch_ref(conn, "covering", covering_ref)
    if covering["mare_id"] != mare["id"]:
        raise ConflictError("covering belongs to another mare",
                            detail=str(covering["ref"]))
    if covering["status"] != "completed":
        raise ConflictError("foaling needs a completed covering",
                            detail=str(covering["ref"]))
    existing = conn.execute("SELECT ref FROM foalings WHERE covering_id = ?",
                            (covering["id"],)).fetchone()
    if existing is not None:
        raise ConflictError("covering already has a foaling",
                            detail=str(existing[0]))
    gestation = days_between(str(covering["covering_on"]), day)
    if outcome == "aborted":
        if gestation <= 0:
            raise ConflictError("foaled_on must follow covering_on", detail=day)
    elif not GESTATION_MIN_DAYS <= gestation <= GESTATION_MAX_DAYS:
        raise ConflictError(
            f"gestation {gestation} days outside"
            f" {GESTATION_MIN_DAYS}-{GESTATION_MAX_DAYS}", detail=day)
    return covering


def get_foaling(store: Store, ref: str) -> dict[str, object]:
    return get_joined(store, "foaling", ref, _SELECT, "f", foaling_view)


_SORTS = {"ref": "f.ref", "foaled_on": "f.foaled_on", "mare": "m.name",
          "outcome": "f.outcome", "assistance": "f.assistance"}


def list_foalings(store: Store, *, page: Page, sort: str = "foaled_on",
                  outcome: str | None = None, assistance: str | None = None,
                  mare_ref: str | None = None, covering_ref: str | None = None,
                  from_on: str | None = None,
                  to_on: str | None = None) -> dict[str, object]:
    """Paged foalings; exact filters and an inclusive date window."""
    clauses, params = choice_filters(
        (("f.outcome", outcome, FOALING_OUTCOMES),
         ("f.assistance", assistance, ASSISTANCE_KINDS)))
    ref_filter(clauses, params, "m.ref", mare_ref, "mare ref")
    ref_filter(clauses, params, "c.ref", covering_ref, "covering ref")
    window_clauses(clauses, params, "f.foaled_on", from_on, to_on)
    where = where_of(clauses)
    return paged_view(store, alias="f", from_where=_FROM + where, params=params,
                      page=page, sort=sort, sorts=_SORTS, view=foaling_view,
                      select=_SELECT, where=where)
