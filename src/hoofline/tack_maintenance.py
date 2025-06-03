"""Tack maintenance and safety checks (migrations 72-73).

Maintenance kinds are ``clean``, ``repair``, and ``fit_check``.
A fit check is saddle-only and schedules the next one 180 days
out (stored ``next_due_on``, never recomputed on read). A repair
recorded on a repair-status item completes the repair: condition
becomes ``worn`` and the item returns to ``stored``. Checks are
pass/fail inspections; a fail parks the item in repair and ends
any active assignment on the check date. See ``docs/tack.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.tack_common import meta


def maintenance_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    item = conn.execute("SELECT ref, name, kind FROM tack_items WHERE id = ?",
                        (row["item_id"],)).fetchone()
    return {
        "id": int(str(row["id"])), "item_ref": str(item[0]) if item else None,
        "item_name": str(item[1]) if item else None,
        "kind": str(row["kind"]), "at": str(row["at"]),
        "cost_cents": int(str(row["cost_cents"])),
        "next_due_on": row["next_due_on"], "note": row["note"], **meta(row),
    }
