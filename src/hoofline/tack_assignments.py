"""Tack assignments: one active assignment per item, dated history.

Assigning moves ``stored -> in_use``; unassigning closes the row
with ``to_date``. Owner tack only fits that owner's horses; repair,
retired, lost, or loaned items cannot be assigned. See docs/tack.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.tack_common import meta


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
