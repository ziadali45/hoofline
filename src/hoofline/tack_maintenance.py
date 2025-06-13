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

from hoofline.errors import ConflictError
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.tack_common import MAINTENANCE_KINDS, audit, fetch_ref, fit_due_on, meta
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
)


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


def record_maintenance(store: Store, *, actor: str, ref: str, kind: str, on: str,
                       cost_cents: int, note: str | None = None) -> dict[str, object]:
    """Record clean/repair/fit_check work on an item, dated ``on``."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", MAINTENANCE_KINDS)
    day = parse_iso_date(on, "on")
    cost = require_money_cents(cost_cents, "cost_cents")
    clean_note = optional_text(note, "note", max_length=500)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        item = fetch_ref(conn, "tack item", ref)
        if item["status"] in ("retired", "lost"):
            raise ConflictError(f"{item['status']} item takes no maintenance", detail=ref)
        if clean_kind == "fit_check" and item["kind"] != "saddle":
            raise ConflictError("fit checks are for saddles only", detail=ref)
        next_due = fit_due_on(day) if clean_kind == "fit_check" else None
        cursor = conn.execute(
            "INSERT INTO tack_maintenance (item_id, at, kind, cost_cents, next_due_on,"
            " note, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (item["id"], day, clean_kind, cost, next_due, clean_note,
             stamp, who, stamp, who))
        if clean_kind == "repair" and item["status"] == "repair":
            conn.execute(
                "UPDATE tack_items SET status = 'stored', condition = 'worn',"
                " updated_at = ?, updated_by = ? WHERE id = ?", (stamp, who, item["id"]))
        audit(conn, who, f"tack.maintain.{clean_kind}", ref,
              {"on": day, "cost_cents": cost, "next_due_on": next_due}, stamp)
        row = conn.execute("SELECT * FROM tack_maintenance WHERE id = ?",
                           (cursor.lastrowid,)).fetchone()
        return maintenance_view(conn, dict(row))
