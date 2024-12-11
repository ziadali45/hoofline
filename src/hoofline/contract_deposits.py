"""Contract deposits and itemized deductions (migration 28).

Returns may never exceed ``held - deductions - already returned``;
over-return is a conflict, never a clamp. History is append-only.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import NotFoundError
from hoofline.validation import require_int


def _deductions_cents(conn: sqlite3.Connection, deposit_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) FROM deposit_deductions"
        " WHERE deposit_id = ?",
        (deposit_id,),
    ).fetchone()
    return int(row[0])


def _deposit_view(
    conn: sqlite3.Connection, row: dict[str, object], contract_ref: str
) -> dict[str, object]:
    held = int(str(row["amount_cents"]))
    returned = int(str(row["returned_cents"]))
    deducted = _deductions_cents(conn, int(str(row["id"])))
    return {
        "id": int(str(row["id"])),
        "contract_ref": contract_ref,
        "amount_cents": held,
        "held_on": str(row["held_on"]),
        "deducted_cents": deducted,
        "returned_cents": returned,
        "returnable_cents": held - deducted - returned,
        "returned_on": row["returned_on"],
        "status": str(row["status"]),
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
    }


def _fetch_deposit(conn: sqlite3.Connection, deposit_id: int) -> dict[str, object]:
    clean = require_int(deposit_id, "deposit_id", minimum=1)
    row = conn.execute("SELECT * FROM deposits WHERE id = ?", (clean,)).fetchone()
    if row is None:
        raise NotFoundError("deposit not found", detail=str(clean))
    return dict(row)
