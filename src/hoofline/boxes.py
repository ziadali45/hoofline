"""Boxes (stables) and horse-to-box assignments.

Stored box status is ``available | maintenance | retired``;
``occupied`` is derived from an assignment covering a given date, so
future and past assignments never corrupt the stored state. The
design state machine reads: available -> occupied (derived) ->
available, available -> maintenance -> available, available ->
retired (terminal). Assignments are half-open ``[from_date, to_date)``
with ``to_date`` null meaning open-ended; touching ranges do not
conflict. Overlap is checked for both the box and the horse inside
one ``BEGIN IMMEDIATE`` transaction. ``horse_id`` is a plain integer
(see :mod:`hoofline.yard_common`); isolation boxes require the caller
to assert the horse's isolation flag explicitly.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone

from hoofline.errors import ConflictError
from hoofline.records import Page, new_reference
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)
from hoofline.yard_common import (
    audit,
    fetch_by_ref,
    fetch_one,
    get_by_id,
    list_page,
    meta_values,
    require_horse_id,
    require_id,
    require_transition,
    touch,
)

BOX_KINDS = ("standard", "foaling", "isolation")
BOX_STATUSES = ("available", "maintenance", "retired")
BOX_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "available": ("maintenance", "retired"),
    "maintenance": ("available",),
    "retired": (),
}
MIN_SIZE_X10, MAX_SIZE_X10 = 50, 1000


def add_box(
    store: Store,
    *,
    actor: str,
    barn: str,
    name: str,
    size_m2_x10: int,
    kind: str,
) -> dict[str, object]:
    """Create an available box; barn+name must be unique."""
    who = require_actor(actor)
    clean_barn = require_text(barn, "barn", max_length=120)
    clean_name = require_text(name, "name", max_length=120)
    size = require_int(size_m2_x10, "size_m2_x10", minimum=MIN_SIZE_X10, maximum=MAX_SIZE_X10)
    clean_kind = require_choice(kind, "kind", BOX_KINDS)
    ref = new_reference("BOX")
    with store.transaction() as conn:
        clash = conn.execute(
            "SELECT id FROM boxes WHERE barn = ? AND name = ?", (clean_barn, clean_name)
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                "box already exists in barn", detail=f"{clean_barn}/{clean_name}"
            )
        try:
            cursor = conn.execute(
                "INSERT INTO boxes (ref, barn, name, size_m2_x10, kind, status,"
                " created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, 'available', ?, ?, ?, ?)",
                (ref, clean_barn, clean_name, size, clean_kind, *meta_values(who)),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("box reference or name clash", detail=str(exc)) from None
        box_id = int(cursor.lastrowid or 0)
        audit(conn, who, "box.add", "box", box_id, {"ref": ref, "kind": clean_kind})
        return fetch_one(conn, "boxes", box_id, "box")


def get_box(store: Store, box_id: int) -> dict[str, object]:
    """Fetch one box by id."""
    return get_by_id(store, "boxes", require_id(box_id, "box_id"), "box")


def get_box_by_ref(store: Store, ref: str) -> dict[str, object]:
    """Fetch one box by its ``BOX-`` reference."""
    return fetch_by_ref(store, "boxes", require_text(ref, "ref", max_length=20), "box")
