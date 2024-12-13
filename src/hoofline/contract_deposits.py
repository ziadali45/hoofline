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
from hoofline.validation import MAX_NAME as _MAX_NAME
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_int,
    require_money_cents,
    require_text,
)


def _deductions_cents(conn: sqlite3.Connection, deposit_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) FROM deposit_deductions WHERE deposit_id = ?",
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
    return _deposit_view(store.conn, deposit, _contract_ref(store.conn, deposit))


def deduct_deposit(
    store: Store,
    *,
    actor: str,
    deposit_id: int,
    code: str,
    description: str,
    amount_cents: int,
    deducted_on: str,
) -> dict[str, object]:
    """Itemize one deduction; it may not exceed the returnable sum."""
    who = require_actor(actor)
    clean_code = cc.clean_code(code)
    clean_desc = require_text(description, "description", max_length=_MAX_NAME)
    amount = require_money_cents(amount_cents, "amount_cents")
    if amount == 0:
        raise ValidationError("amount_cents must be positive", detail="0")
    deducted = parse_iso_date(deducted_on, "deducted_on")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        deposit = _fetch_deposit(conn, deposit_id)
        contract = cc.fetch_contract(conn, _contract_ref(conn, deposit))
        view_before = _deposit_view(conn, deposit, str(contract["ref"]))
        if deducted < str(deposit["held_on"]):
            raise ValidationError("deducted_on is before held_on", detail=deducted)
        if amount > int(str(view_before["returnable_cents"])):
            raise ConflictError(
                "deduction exceeds the returnable deposit balance",
                detail=f"{amount} > {view_before['returnable_cents']}",
            )
        conn.execute(
            "INSERT INTO deposit_deductions (deposit_id, code, description,"
            " amount_cents, deducted_on, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (deposit["id"], clean_code, clean_desc, amount, deducted, stamp, who, stamp, who),
        )
        view = _deposit_view(conn, _fetch_deposit(conn, deposit_id), str(contract["ref"]))
        cc.audit_contract(conn, who, "contract.deposit.deduct", contract, view, stamp)
    return view


def _contract_ref(conn: sqlite3.Connection, deposit: dict[str, object]) -> str:
    row = conn.execute(
        "SELECT ref FROM contracts WHERE id = ?", (deposit["contract_id"],)
    ).fetchone()
    if row is None:
        raise NotFoundError("contract not found", detail=str(deposit["contract_id"]))
    return str(row[0])


def return_deposit(
    store: Store, *, actor: str, deposit_id: int, amount_cents: int, returned_on: str
) -> dict[str, object]:
    """Return part or all of the returnable balance, never more."""
    who = require_actor(actor)
    amount = require_money_cents(amount_cents, "amount_cents")
    if amount == 0:
        raise ValidationError("amount_cents must be positive", detail="0")
    returned = parse_iso_date(returned_on, "returned_on")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        deposit = _fetch_deposit(conn, deposit_id)
        ref = _contract_ref(conn, deposit)
        contract = cc.fetch_contract(conn, ref)
        before = _deposit_view(conn, deposit, ref)
        if returned < str(deposit["held_on"]):
            raise ValidationError("returned_on is before held_on", detail=returned)
        if amount > int(str(before["returnable_cents"])):
            raise ConflictError(
                "return exceeds held minus deductions and prior returns",
                detail=f"{amount} > {before['returnable_cents']}",
            )
        new_returned = int(str(deposit["returned_cents"])) + amount
        remaining = int(str(before["returnable_cents"])) - amount
        status = "returned" if remaining == 0 else "part_returned"
        conn.execute(
            "UPDATE deposits SET returned_cents = ?, returned_on = ?, status = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (new_returned, returned, status, stamp, who, deposit["id"]),
        )
        view = _deposit_view(conn, _fetch_deposit(conn, deposit_id), ref)
        cc.audit_contract(conn, who, "contract.deposit.return", contract, view, stamp)
    return view


def list_deposits(
    store: Store, *, ref: str, page: Page, sort: str = "held_on", status: str | None = None
) -> dict[str, object]:
    """Bounded deposits for a contract with held/returnable totals."""
    contract = cc.fetch_contract(store.conn, ref)
    result = cc.list_child(
        store, "deposits", int(str(contract["id"])), page=page, sort=sort, status=status
    )
    items = result["items"]
    assert isinstance(items, list)
    views = [_deposit_view(store.conn, item, ref) for item in items]
    result["items"] = views
    result["held_cents"] = sum(int(str(view["amount_cents"])) for view in views)
    result["returnable_cents"] = sum(int(str(view["returnable_cents"])) for view in views)
    return result
