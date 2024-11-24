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
