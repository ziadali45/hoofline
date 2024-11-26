"""Credit notes and allocations (migration 34).

A credit note is money owed back to an owner: issued against a
source invoice (void, overpayment) or standalone, then applied to
one or more open invoices through allocation rows. Applying never
exceeds the credit remainder or the invoice balance, and both
sides move in one ``BEGIN IMMEDIATE`` transaction with audit.
Status is ``issued`` while any remainder is unapplied and becomes
``applied`` exactly when the remainder reaches zero.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.billing_common import (
    MAX_CENTS,
    audit,
    balance_of,
    invoice_row,
    owner_row,
    refresh_invoice_status,
)
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_int, require_text


def credit_view(row: dict[str, object]) -> dict[str, object]:
    """Public projection of one credit_notes row, remainder shown."""
    amount = int(str(row["amount_cents"]))
    applied = int(str(row["applied_cents"]))
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "owner_id": int(str(row["owner_id"])),
        "invoice_id": row["invoice_id"],
        "amount_cents": amount,
        "applied_cents": applied,
        "remaining_cents": amount - applied,
        "reason": str(row["reason"]),
        "issued_on": str(row["issued_on"]),
        "status": str(row["status"]),
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
        "updated_at": str(row["updated_at"]),
        "updated_by": str(row["updated_by"]),
    }


def credit_row(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Fetch one credit note by reference inside a transaction."""
    cleaned = require_text(ref, "credit ref", max_length=20)
    row = conn.execute("SELECT * FROM credit_notes WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("credit note not found", detail=cleaned)
    return dict(row)


def insert_credit_conn(
    conn: sqlite3.Connection,
    *,
    actor: str,
    owner_id: int,
    invoice_id: int | None,
    amount_cents: int,
    reason: str,
    issued_on: str,
    stamp: str,
) -> dict[str, object]:
    """Insert a credit note inside a caller's transaction."""
    amount = require_int(amount_cents, "amount_cents", minimum=1, maximum=MAX_CENTS)
    clean_reason = require_text(reason, "reason", max_length=300)
    issued = parse_iso_date(issued_on, "issued_on")
    ref = new_reference("CRN")
    conn.execute(
        "INSERT INTO credit_notes (ref, owner_id, invoice_id, amount_cents, applied_cents,"
        " reason, issued_on, status, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, 0, ?, ?, 'issued', ?, ?, ?, ?)",
        (ref, owner_id, invoice_id, amount, clean_reason, issued, stamp, actor, stamp, actor),
    )
    audit(
        conn,
        actor,
        "credit.issue",
        "credit_note",
        ref,
        {"owner_id": owner_id, "amount_cents": amount, "invoice_id": invoice_id},
        stamp,
    )
    return credit_row(conn, ref)


def apply_credit_conn(
    conn: sqlite3.Connection,
    *,
    actor: str,
    credit: dict[str, object],
    invoice: dict[str, object],
    amount_cents: int,
    applied_on: str,
    stamp: str,
) -> dict[str, object]:
    """Allocate credit to an open invoice; both balances move together.

    The caller holds ``BEGIN IMMEDIATE`` and passes freshly read
    rows, so the remainder/balance checks cannot race a payment.
    """
    amount = require_int(amount_cents, "amount_cents", minimum=1, maximum=MAX_CENTS)
    applied_day = parse_iso_date(applied_on, "applied_on")
    if credit["owner_id"] != invoice["owner_id"]:
        raise ConflictError(
            "credit owner does not match invoice owner",
            detail=f"{credit['ref']} vs {invoice['ref']}",
        )
    if invoice["status"] not in ("issued", "part_paid", "overdue"):
        raise ConflictError(
            "credit can only apply to an open invoice",
            detail=f"{invoice['ref']} is {invoice['status']}",
        )
    remaining = int(str(credit["amount_cents"])) - int(str(credit["applied_cents"]))
    if amount > remaining:
        raise ConflictError(
            "credit amount exceeds remaining credit",
            detail=f"{amount} > {remaining} cents",
        )
    if amount > balance_of(invoice):
        raise ConflictError(
            "credit amount exceeds invoice balance",
            detail=f"{amount} > {balance_of(invoice)} cents",
        )
    conn.execute(
        "INSERT INTO credit_allocations (credit_id, invoice_id, amount_cents,"
        " applied_on, actor, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (credit["id"], invoice["id"], amount, applied_day, actor, stamp),
    )
    new_applied = int(str(credit["applied_cents"])) + amount
    new_status = "applied" if new_applied == int(str(credit["amount_cents"])) else "issued"
    conn.execute(
        "UPDATE credit_notes SET applied_cents = ?, status = ?,"
        " updated_at = ?, updated_by = ? WHERE id = ?",
        (new_applied, new_status, stamp, actor, credit["id"]),
    )
    conn.execute(
        "UPDATE invoices SET credited_cents = credited_cents + ?,"
        " updated_at = ?, updated_by = ? WHERE id = ?",
        (amount, stamp, actor, invoice["id"]),
    )
    audit(
        conn,
        actor,
        "credit.apply",
        "credit_note",
        str(credit["ref"]),
        {"invoice_ref": invoice["ref"], "amount_cents": amount},
        stamp,
    )
    refresh_invoice_status(conn, int(str(invoice["id"])), actor, date.fromisoformat(applied_day))
    return credit_row(conn, str(credit["ref"]))


def issue_credit(
    store: Store,
    *,
    actor: str,
    owner_id: int,
    amount_cents: int,
    reason: str,
    issued_on: str,
    invoice_ref: str | None = None,
) -> dict[str, object]:
    """Issue a credit note, optionally sourced from one invoice."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        owner_row(conn, owner_id)
        invoice_id: int | None = None
        if invoice_ref is not None:
            source = invoice_row(conn, invoice_ref)
            if int(str(source["owner_id"])) != owner_id:
                raise ConflictError("source invoice belongs to another owner", detail=invoice_ref)
            invoice_id = int(str(source["id"]))
        row = insert_credit_conn(
            conn,
            actor=who,
            owner_id=owner_id,
            invoice_id=invoice_id,
            amount_cents=amount_cents,
            reason=reason,
            issued_on=issued_on,
            stamp=stamp,
        )
        return credit_view(row)


def apply_credit(
    store: Store,
    *,
    actor: str,
    credit_ref: str,
    invoice_ref: str,
    amount_cents: int,
    applied_on: str,
) -> dict[str, object]:
    """Apply part or all of a credit note to an open invoice."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = apply_credit_conn(
            conn,
            actor=who,
            credit=credit_row(conn, credit_ref),
            invoice=invoice_row(conn, invoice_ref),
            amount_cents=amount_cents,
            applied_on=applied_on,
            stamp=stamp,
        )
        return credit_view(row)


def get_credit(store: Store, ref: str) -> dict[str, object]:
    """One credit note by reference, with its allocations."""
    row = credit_row(store.conn, ref)
    view = credit_view(row)
    allocations = store.query(
        "SELECT a.id, a.invoice_id, i.ref AS invoice_ref, a.amount_cents,"
        " a.applied_on, a.actor FROM credit_allocations a"
        " JOIN invoices i ON i.id = a.invoice_id WHERE a.credit_id = ? ORDER BY a.id",
        (row["id"],),
    )
    view["allocations"] = [
        {
            "id": int(str(item["id"])),
            "invoice_id": int(str(item["invoice_id"])),
            "invoice_ref": str(item["invoice_ref"]),
            "amount_cents": int(str(item["amount_cents"])),
            "applied_on": str(item["applied_on"]),
            "actor": str(item["actor"]),
        }
        for item in allocations
    ]
    return view


_CREDIT_SORTS = {
    "ref": "ref",
    "issued_on": "issued_on",
    "amount_cents": "amount_cents",
    "status": "status",
    "created_at": "created_at",
}


def list_credits(
    store: Store,
    *,
    page: Page,
    sort: str = "issued_on",
    owner_id: int | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """Paged credit notes; exact owner/status filters, allow-list sort."""
    field, descending = require_sort(sort, tuple(_CREDIT_SORTS))
    clauses: list[str] = []
    params: list[object] = []
    if owner_id is not None:
        clauses.append("owner_id = ?")
        params.append(require_int(owner_id, "owner_id", minimum=1))
    if status is not None:
        if status not in ("issued", "applied"):
            raise ValidationError("status must be issued or applied", detail=status)
        clauses.append("status = ?")
        params.append(status)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT * FROM credit_notes{where}"
        f" ORDER BY {_CREDIT_SORTS[field]} {direction}, id LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    total_row = store.query_one(f"SELECT COUNT(*) AS n FROM credit_notes{where}", tuple(params))
    total = int(str(total_row["n"])) if total_row else 0
    return page_of([credit_view(row) for row in rows], total, page)
