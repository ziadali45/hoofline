"""Tack assignments: one active assignment per item, dated history.

Assigning moves ``stored -> in_use``; unassigning closes the row
with ``to_date``. Owner tack only fits that owner's horses; repair,
retired, lost, or loaned items cannot be assigned. See docs/tack.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.tack_common import audit, fetch_ref, item_view, meta
from hoofline.tack_items import active_loan_id
from hoofline.validation import parse_iso_date, require_actor


def assignment_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    item = conn.execute("SELECT ref, name, kind FROM tack_items WHERE id = ?",
                        (row["item_id"],)).fetchone()
    horse = conn.execute("SELECT ref, name FROM horses WHERE id = ?",
                         (row["horse_id"],)).fetchone()
    return {
        "id": int(str(row["id"])), "item_ref": str(item[0]) if item else None,
        "item_name": str(item[1]) if item else None,
        "kind": str(item[2]) if item else None,
        "horse_ref": str(horse[0]) if horse else None,
        "horse_name": str(horse[1]) if horse else None,
        "from_date": str(row["from_date"]), "to_date": row["to_date"],
        "active": row["to_date"] is None, **meta(row),
    }


def assign_item(store: Store, *, actor: str, ref: str, horse_ref: str,
                from_date: str) -> dict[str, object]:
    """Assign a stored item to a horse from a yard date."""
    who = require_actor(actor)
    start = parse_iso_date(from_date, "from_date")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        item = fetch_ref(conn, "tack item", ref)
        horse = fetch_ref(conn, "horse", horse_ref)
        if item["status"] != "stored":
            raise ConflictError(f"{item['status']} item cannot be assigned", detail=ref)
        if active_loan_id(conn, item["id"]) is not None:
            raise ConflictError("item is out on loan", detail=ref)
        if horse["status"] in ("retired", "deceased", "expected"):
            raise ConflictError(f"{horse['status']} horse cannot take tack", detail=horse_ref)
        if item["owner_id"] is not None:
            owns = conn.execute(
                "SELECT 1 FROM horse_owners WHERE horse_id = ? AND owner_id = ?",
                (horse["id"], item["owner_id"])).fetchone()
            if owns is None:
                raise ConflictError("owner tack only fits that owner's horses", detail=ref)
        conn.execute(
            "INSERT INTO tack_assignments (item_id, horse_id, from_date, created_at,"
            " created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (item["id"], horse["id"], start, stamp, who, stamp, who))
        conn.execute(
            "UPDATE tack_items SET status = 'in_use', updated_at = ?, updated_by = ?"
            " WHERE id = ?", (stamp, who, item["id"]))
        audit(conn, who, "tack.assign", ref,
              {"horse_ref": horse_ref, "from_date": start}, stamp)
        return item_view(conn, fetch_ref(conn, "tack item", ref))
