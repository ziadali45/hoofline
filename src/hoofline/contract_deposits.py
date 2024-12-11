"""Contract deposits and itemized deductions (migration 28).

Returns may never exceed ``held - deductions - already returned``;
over-return is a conflict, never a clamp. History is append-only.
"""

from __future__ import annotations

import sqlite3

from hoofline import contract_common as cc
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    MAX_NAME,
    parse_iso_date,
    require_actor,
    require_int,
    require_money_cents,
    require_text,
)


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


def hold_deposit(
    store: Store, *, actor: str, ref: str, amount_cents: int, held_on: str
) -> dict[str, object]:
    """Hold a deposit against a non-terminal contract."""
    who = require_actor(actor)
    amount = require_money_cents(amount_cents, "amount_cents")
    if amount == 0:
        raise ValidationError("amount_cents must be positive", detail="0")
    held = parse_iso_date(held_on, "held_on")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        contract = cc.mutable_contract(conn, ref)
        cursor = conn.execute(
            "INSERT INTO deposits (contract_id, amount_cents, held_on, status,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 'held', ?, ?, ?, ?)",
            (contract["id"], amount, held, stamp, who, stamp, who),
        )
        cc.touch_contract(conn, int(str(contract["id"])), who, stamp)
        view = _deposit_view(conn, _fetch_deposit(conn, int(cursor.lastrowid or 0)), ref)
        cc.audit_contract(conn, who, "contract.deposit.hold", contract, view, stamp)
    return view


def get_deposit(store: Store, deposit_id: int) -> dict[str, object]:
    """One deposit view with its contract reference."""
    deposit = _fetch_deposit(store.conn, deposit_id)
    contract = store.query_one(
        "SELECT ref FROM contracts WHERE id = ?", (deposit["contract_id"],)
    )
    return _deposit_view(store.conn, deposit, str(contract["ref"]) if contract else "")
