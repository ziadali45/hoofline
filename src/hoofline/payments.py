"""Payments (migration 33): recorded -> cleared -> bounced.

Recording a payment allocates it against the invoice balance in
one ``BEGIN IMMEDIATE`` transaction: the invoice row is re-read
inside the transaction, so two payments cannot both spend the
same balance. Overpayment is a conflict unless ``to_credit`` is
set, in which case the balance portion is the payment and the
excess becomes a credit note for the owner. A bounced payment
reopens the balance it had settled; history is never edited.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.billing_common import (
    MAX_CENTS,
    PAYMENT_METHODS,
    PAYMENT_TRANSITIONS,
    audit,
    balance_of,
    check_transition,
    invoice_row,
    refresh_invoice_status,
)
from hoofline.credits import credit_view, insert_credit_conn
from hoofline.errors import ConflictError, NotFoundError
from hoofline.invoices import view_conn
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)


def payment_view(row: dict[str, object]) -> dict[str, object]:
    """Public projection of one payments row."""
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "invoice_id": int(str(row["invoice_id"])),
        "amount_cents": int(str(row["amount_cents"])),
        "method": str(row["method"]),
        "received_on": str(row["received_on"]),
        "status": str(row["status"]),
        "cleared_on": row["cleared_on"],
        "bounced_on": row["bounced_on"],
        "bounce_reason": row["bounce_reason"],
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
        "updated_at": str(row["updated_at"]),
        "updated_by": str(row["updated_by"]),
    }


def _payment_row(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "payment ref", max_length=20)
    row = conn.execute("SELECT * FROM payments WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("payment not found", detail=cleaned)
    return dict(row)


def _insert_payment_conn(
    conn: sqlite3.Connection,
    *,
    actor: str,
    invoice: dict[str, object],
    applied_cents: int,
    tendered_cents: int,
    method: str,
    received_on: str,
    stamp: str,
) -> dict[str, object]:
    """Insert the payment row and move paid_cents, same transaction."""
    ref = new_reference("PAY")
    conn.execute(
        "INSERT INTO payments (ref, invoice_id, amount_cents, method, received_on,"
        " status, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, 'recorded', ?, ?, ?, ?)",
        (ref, invoice["id"], applied_cents, method, received_on, stamp, actor, stamp, actor),
    )
    conn.execute(
        "UPDATE invoices SET paid_cents = paid_cents + ?,"
        " updated_at = ?, updated_by = ? WHERE id = ?",
        (applied_cents, stamp, actor, invoice["id"]),
    )
    audit(
        conn, actor, "payment.record", "payment", ref,
        {"invoice_ref": invoice["ref"], "amount_cents": applied_cents,
         "tendered_cents": tendered_cents, "method": method},
        stamp,
    )
    return payment_view(_payment_row(conn, ref))
