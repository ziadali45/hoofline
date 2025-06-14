"""Tack loans: borrow an item out, return it, overdue tracking.

One active loan per item (partial unique index). Only ``stored``
items can be loaned: assigned, repair, retired, or lost items are
refused, as is a second loan while one is out. ``due_on`` is a
yard date on/after the out date; a loan is overdue when
``due_on < today`` and it has not been returned. Returning stamps
``returned_at`` and never edits the loan terms. See docs/tack.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.tack_common import meta


def loan_view(conn: sqlite3.Connection, row: dict[str, object], *,
              today: str | None = None) -> dict[str, object]:
    item = conn.execute("SELECT ref, name, kind FROM tack_items WHERE id = ?",
                        (row["item_id"],)).fetchone()
    overdue = bool(today and row["returned_at"] is None and str(row["due_on"]) < today)
    return {
        "id": int(str(row["id"])), "item_ref": str(item[0]) if item else None,
        "item_name": str(item[1]) if item else None,
        "borrower": str(row["borrower"]), "out_at": str(row["out_at"]),
        "due_on": str(row["due_on"]), "returned_at": row["returned_at"],
        "active": row["returned_at"] is None, "overdue": overdue, **meta(row),
    }
