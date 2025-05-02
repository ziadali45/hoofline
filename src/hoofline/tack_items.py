"""Tack items: create, show, list, condition and lifecycle moves.

Yard-owned when ``owner_ref`` is null, else that owner's item,
assignable only to their horses. New items start ``stored`` (or
``repair``); ``retired``/``lost`` are terminal, loss needs a note,
and nothing is hard-deleted. See ``docs/tack.md``.
"""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.records import new_reference, utc_now_iso
from hoofline.store import Store
from hoofline.tack_common import CONDITIONS, KINDS, audit, fetch_ref, item_view
from hoofline.validation import (
    optional_text, parse_iso_date, require_actor, require_choice,
    require_money_cents, require_text,
)


def add_item(store: Store, *, actor: str, kind: str, name: str, size: str | None,
             owner_ref: str | None, condition: str, purchase_cents: int,
             purchased_on: str) -> dict[str, object]:
    """Create a stored (or repair) item with a fresh ``TAC-`` ref."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", KINDS)
    clean_name = require_text(name, "name", max_length=120)
    clean_size = optional_text(size, "size", max_length=40)
    clean_condition = require_choice(condition, "condition", CONDITIONS)
    purchase = require_money_cents(purchase_cents, "purchase_cents")
    bought = parse_iso_date(purchased_on, "purchased_on")
    status = "repair" if clean_condition == "repair" else "stored"
    stamp = utc_now_iso()
    with store.transaction() as conn:
        owner_id = None
        if owner_ref is not None:
            owner = fetch_ref(conn, "owner", owner_ref)
            if owner["status"] == "archived":
                raise ConflictError("archived owner cannot own tack", detail=str(owner["ref"]))
            owner_id = int(str(owner["id"]))
        ref = new_reference("TAC")
        conn.execute(
            "INSERT INTO tack_items (ref, kind, name, size, owner_id, condition, status,"
            " purchase_cents, purchased_on, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ref, clean_kind, clean_name, clean_size, owner_id, clean_condition,
             status, purchase, bought, stamp, who, stamp, who),
        )
        audit(conn, who, "tack.add", ref,
              {"kind": clean_kind, "condition": clean_condition, "status": status,
               "purchase_cents": purchase, "owner_ref": owner_ref}, stamp)
        row = fetch_ref(conn, "tack item", ref)
        return item_view(conn, row)
