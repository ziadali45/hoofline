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

from hoofline import breeding_common as _bc
from hoofline.breeding_common import Page
from hoofline.errors import ConflictError
from hoofline.schema.breeding_migrations import CHECK_METHODS, CHECK_RESULTS
from hoofline.store import Store

CHECK_MIN_DAYS, audit = _bc.CHECK_MIN_DAYS, _bc.audit
days_between, expected_foaling_on = _bc.days_between, _bc.expected_foaling_on
fetch_ref, get_joined, join_horse = _bc.fetch_ref, _bc.get_joined, _bc.join_horse
label_fields, labelled, listing, meta = _bc.label_fields, _bc.labelled, _bc.listing, _bc.meta
new_reference, optional_text = _bc.new_reference, _bc.optional_text
parse_iso_date, require_actor = _bc.parse_iso_date, _bc.require_actor
require_choice, utc_now_iso, view_of = _bc.require_choice, _bc.utc_now_iso, _bc.view_of

_SELECT = (
    "SELECT p.*, c.ref AS covering_ref, "
    + labelled("m", "mare")
    + " FROM pregnancy_checks p JOIN coverings c ON c.id = p.covering_id"
    + join_horse("m", "p.mare_id")
)
_FROM = "pregnancy_checks p JOIN coverings c ON c.id = p.covering_id" + join_horse("m", "p.mare_id")


def check_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "covering_ref": row["covering_ref"],
        **label_fields(row, "mare"),
        "checked_on": str(row["checked_on"]),
        "method": str(row["method"]),
        "result": str(row["result"]),
        "expected_foaling_on": row["expected_foaling_on"],
        "next_check_on": row["next_check_on"],
        "note": row["note"],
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
        (covering_id,),
    ).fetchone()
    return str(row[0]) if row else None


def record_check(
    store: Store,
    *,
    actor: str,
    covering_ref: str,
    checked_on: str,
    method: str,
    result: str,
    next_check_on: str | None = None,
    note: str | None = None,
) -> dict[str, object]:
    """Append one pregnancy check to a completed covering."""
    who = require_actor(actor)
    clean_method = require_choice(method, "method", CHECK_METHODS)
    clean_result = require_choice(result, "result", CHECK_RESULTS)
    day = parse_iso_date(checked_on, "checked_on")
    next_day = parse_iso_date(next_check_on, "next_check_on") if next_check_on is not None else None
    if next_day is not None and next_day <= day:
        raise ConflictError("next_check_on must follow checked_on", detail=next_day)
    clean_note = optional_text(note, "note")
    stamp, ref = utc_now_iso(), new_reference("PCK")
    with store.transaction() as conn:
        covering = fetch_ref(conn, "covering", covering_ref)
        if covering["status"] != "completed":
            raise ConflictError(
                "pregnancy check needs a completed covering", detail=str(covering["ref"])
            )
        since = days_between(str(covering["covering_on"]), day)
        if since < CHECK_MIN_DAYS[clean_method]:
            raise ConflictError(
                f"{clean_method} check needs {CHECK_MIN_DAYS[clean_method]} days since covering",
                detail=day,
            )
        _check_sequence(conn, covering, clean_result)
        expected = (
            expected_foaling_on(str(covering["covering_on"])) if clean_result == "in_foal" else None
        )
        conn.execute(
            "INSERT INTO pregnancy_checks (ref, covering_id, mare_id,"
            " checked_on, method, result, expected_foaling_on,"
            " next_check_on, note, created_at, created_by, updated_at,"
            " updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ref,
                covering["id"],
                covering["mare_id"],
                day,
                clean_method,
                clean_result,
                expected,
                next_day,
                clean_note,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        audit(
            conn,
            who,
            "breeding.check.record",
            ref,
            {
                "covering": covering["ref"],
                "method": clean_method,
                "result": clean_result,
                "checked_on": day,
                "expected_foaling_on": expected,
            },
            stamp,
        )
        return _view_of(conn, ref)



def _check_sequence(conn: sqlite3.Connection, covering: dict[str, object],
                    result: str) -> None:
    """Result order rules: no check after foaling, lost needs
    a prior in_foal, and in_foal cannot reopen a closed covering."""
    foaled = conn.execute("SELECT ref FROM foalings WHERE covering_id = ?",
                          (covering["id"],)).fetchone()
    if foaled is not None:
        raise ConflictError("covering already has a foaling",
                            detail=str(foaled[0]))
    latest = _latest_result(conn, covering["id"])
    if result == "in_foal" and latest in ("lost", "not_in_foal"):
        raise ConflictError("pregnancy already closed for this covering",
                            detail=str(covering["ref"]))
    if result == "lost" and latest != "in_foal":
        raise ConflictError("lost needs a prior in_foal check",
                            detail=str(covering["ref"]))


def get_check(store: Store, ref: str) -> dict[str, object]:
    return get_joined(store, "pregnancy check", ref, _SELECT, "p", check_view)


_SORTS = {"ref": "p.ref", "checked_on": "p.checked_on", "mare": "m.name",
          "result": "p.result", "expected_foaling_on": "p.expected_foaling_on"}


def list_checks(store: Store, *, page: Page, sort: str = "checked_on",
                result: str | None = None, method: str | None = None,
                covering_ref: str | None = None,
                mare_ref: str | None = None) -> dict[str, object]:
    """Paged pregnancy checks; exact filters, allow-list sort."""
    return listing(
        store, alias="p", from_where=_FROM, select=_SELECT, view=check_view,
        page=page, sort=sort, sorts=_SORTS,
        choices=(("p.result", result, CHECK_RESULTS),
                 ("p.method", method, CHECK_METHODS)),
        refs=(("c.ref", covering_ref, "covering ref"),
              ("m.ref", mare_ref, "mare ref")))
