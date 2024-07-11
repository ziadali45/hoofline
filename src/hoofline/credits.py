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
