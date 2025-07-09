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
    invoice_row,
    refresh_invoice_status,
)
from hoofline.credits import credit_view, insert_credit_conn
from hoofline.errors import ConflictError, NotFoundError
from hoofline.invoices import view_conn
from hoofline.records import (
    Page,
    check_transition,
    new_reference,
    page_of,
    require_sort,
    utc_now_iso,
    where_of,
)
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_int,
    require_text,
)
from hoofline.validation import require_choice as _choice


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
        conn,
        actor,
        "payment.record",
        "payment",
        ref,
        {
            "invoice_ref": invoice["ref"],
            "amount_cents": applied_cents,
            "tendered_cents": tendered_cents,
            "method": method,
        },
        stamp,
    )
    return payment_view(_payment_row(conn, ref))


def record_payment(
    store: Store,
    *,
    actor: str,
    invoice_ref: str,
    amount_cents: int,
    method: str,
    received_on: str,
    to_credit: bool = False,
) -> dict[str, object]:
    """Record a payment against an open invoice balance.

    Returns the payment (``None`` when the whole amount went to
    credit), the credit note for any excess, and the invoice.
    """
    who = require_actor(actor)
    amount = require_int(amount_cents, "amount_cents", minimum=1, maximum=MAX_CENTS)
    clean_method = _choice(method, "method", PAYMENT_METHODS)
    received = parse_iso_date(received_on, "received_on")
    if not isinstance(to_credit, bool):
        raise ConflictError("to_credit must be boolean", detail=repr(to_credit))
    stamp = utc_now_iso()
    with store.transaction() as conn:
        invoice = invoice_row(conn, invoice_ref)
        if invoice["status"] not in ("issued", "part_paid", "overdue"):
            raise ConflictError(
                "payment needs an open invoice",
                detail=f"{invoice_ref} is {invoice['status']}",
            )
        balance = balance_of(invoice)
        if amount > balance and not to_credit:
            raise ConflictError(
                "payment exceeds invoice balance; pass to_credit for the excess",
                detail=f"{amount} > {balance} cents",
            )
        applied, excess = min(amount, balance), amount - min(amount, balance)
        payment = None
        if applied > 0:
            payment = _insert_payment_conn(
                conn,
                actor=who,
                invoice=invoice,
                applied_cents=applied,
                tendered_cents=amount,
                method=clean_method,
                received_on=received,
                stamp=stamp,
            )
        credit = None
        if excess > 0:
            credit = credit_view(
                insert_credit_conn(
                    conn,
                    actor=who,
                    owner_id=int(str(invoice["owner_id"])),
                    invoice_id=int(str(invoice["id"])),
                    amount_cents=excess,
                    reason=f"overpayment on {invoice_ref}",
                    issued_on=received,
                    stamp=stamp,
                )
            )
        refresh_invoice_status(conn, int(str(invoice["id"])), who, date.fromisoformat(received))
        return {
            "payment": payment,
            "credit": credit,
            "invoice": view_conn(conn, invoice_row(conn, invoice_ref)),
        }


def clear_payment(
    store: Store, *, actor: str, payment_ref: str, cleared_on: str
) -> dict[str, object]:
    """Move recorded -> cleared; cleared date cannot precede receipt."""
    who = require_actor(actor)
    cleared = parse_iso_date(cleared_on, "cleared_on")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = _payment_row(conn, payment_ref)
        check_transition(PAYMENT_TRANSITIONS, "payment", str(row["status"]), "cleared")
        if cleared < str(row["received_on"]):
            raise ConflictError(
                "cleared_on precedes received_on",
                detail=f"{cleared} < {row['received_on']}",
            )
        conn.execute(
            "UPDATE payments SET status = 'cleared', cleared_on = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (cleared, stamp, who, row["id"]),
        )
        audit(conn, who, "payment.clear", "payment", payment_ref, {"cleared_on": cleared}, stamp)
        return payment_view(_payment_row(conn, payment_ref))


def bounce_payment(
    store: Store, *, actor: str, payment_ref: str, bounced_on: str, reason: str
) -> dict[str, object]:
    """Move cleared -> bounced and reopen the settled balance."""
    who = require_actor(actor)
    bounced = parse_iso_date(bounced_on, "bounced_on")
    clean_reason = require_text(reason, "reason", max_length=300)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = _payment_row(conn, payment_ref)
        check_transition(PAYMENT_TRANSITIONS, "payment", str(row["status"]), "bounced")
        if row["cleared_on"] is not None and bounced < str(row["cleared_on"]):
            raise ConflictError(
                "bounced_on precedes cleared_on",
                detail=f"{bounced} < {row['cleared_on']}",
            )
        conn.execute(
            "UPDATE payments SET status = 'bounced', bounced_on = ?, bounce_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (bounced, clean_reason, stamp, who, row["id"]),
        )
        conn.execute(
            "UPDATE invoices SET paid_cents = paid_cents - ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (row["amount_cents"], stamp, who, row["invoice_id"]),
        )
        audit(
            conn,
            who,
            "payment.bounce",
            "payment",
            payment_ref,
            {"bounced_on": bounced, "reason": clean_reason, "amount_cents": row["amount_cents"]},
            stamp,
        )
        refresh_invoice_status(conn, int(str(row["invoice_id"])), who, date.fromisoformat(bounced))
        return payment_view(_payment_row(conn, payment_ref))


def get_payment(store: Store, ref: str) -> dict[str, object]:
    """One payment by reference."""
    return payment_view(_payment_row(store.conn, ref))


_PAYMENT_SORTS = {
    "ref": "p.ref",
    "received_on": "p.received_on",
    "amount_cents": "p.amount_cents",
    "status": "p.status",
    "created_at": "p.created_at",
}


def list_payments(
    store: Store,
    *,
    page: Page,
    sort: str = "received_on",
    invoice_ref: str | None = None,
    status: str | None = None,
    method: str | None = None,
) -> dict[str, object]:
    """Paged payments; exact invoice/status/method filters."""
    field, descending = require_sort(sort, tuple(_PAYMENT_SORTS))
    clauses: list[str] = []
    params: list[object] = []
    if invoice_ref is not None:
        clauses.append("i.ref = ?")
        params.append(require_text(invoice_ref, "invoice ref", max_length=20))
    if status is not None:
        clauses.append("p.status = ?")
        params.append(_choice(status, "status", ("recorded", "cleared", "bounced")))
    if method is not None:
        clauses.append("p.method = ?")
        params.append(_choice(method, "method", PAYMENT_METHODS))
    where = where_of(clauses)
    direction = "DESC" if descending else "ASC"
    base = "payments p JOIN invoices i ON i.id = p.invoice_id"
    rows = store.query(
        f"SELECT p.* FROM {base}{where}"
        f" ORDER BY {_PAYMENT_SORTS[field]} {direction}, p.id LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    total_row = store.query_one(f"SELECT COUNT(*) AS n FROM {base}{where}", tuple(params))
    total = int(str(total_row["n"])) if total_row else 0
    return page_of([payment_view(row) for row in rows], total, page)
