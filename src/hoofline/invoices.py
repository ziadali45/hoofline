"""Invoices and lines (migrations 31-32): draft to paid lifecycle.

Totals are sums of stored line amounts/taxes, never recomputed
from a grand total. Each line stores qty_x100, unit_cents, and the
discount/tax bp used, so a reprint always shows the same arithmetic:
gross = round_half_up(qty_x100 * unit_cents / 100), discount is bp
of gross, amount is gross minus discount, tax is bp of amount.
Monthly livery generation prorates per calendar-month segment.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from hoofline.billing_common import (
    INVOICE_STATUSES,
    INVOICE_TRANSITIONS,
    MAX_CENTS,
    MAX_QTY_X100,
    audit,
    balance_of,
    check_transition,
    clean_code,
    clean_contract_id,
    clean_period,
    due_date,
    invoice_row,
    line_amounts,
    owner_row,
    prorate_monthly,
    resolve_terms_days,
)
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.pricing import price_at_conn
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_int, require_text


@dataclass(frozen=True)
class LineInput:
    """One invoice line as supplied by the caller; amounts derived."""

    code: str
    description: str
    qty_x100: int
    unit_cents: int
    tax_bp: int = 0
    discount_bp: int = 0
    contract_id: int | None = None


def line_view(row: dict[str, object]) -> dict[str, object]:
    """Public projection of one invoice_lines row, arithmetic shown."""
    return {
        "id": int(str(row["id"])),
        "invoice_id": int(str(row["invoice_id"])),
        "code": str(row["code"]),
        "description": str(row["description"]),
        "qty_x100": int(str(row["qty_x100"])),
        "unit_cents": int(str(row["unit_cents"])),
        "discount_bp": int(str(row["discount_bp"])),
        "discount_cents": int(str(row["discount_cents"])),
        "tax_bp": int(str(row["tax_bp"])),
        "amount_cents": int(str(row["amount_cents"])),
        "tax_cents": int(str(row["tax_cents"])),
        "contract_id": row["contract_id"],
    }


def invoice_view(row: dict[str, object], lines: list[dict[str, object]]) -> dict[str, object]:
    """Public projection of an invoice with lines and live balance."""
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "owner_id": int(str(row["owner_id"])),
        "contract_id": row["contract_id"],
        "kind": str(row["kind"]),
        "period_start": str(row["period_start"]),
        "period_end": str(row["period_end"]),
        "issued_on": row["issued_on"],
        "due_on": row["due_on"],
        "terms_days": row["terms_days"],
        "status": str(row["status"]),
        "subtotal_cents": int(str(row["subtotal_cents"])),
        "tax_cents": int(str(row["tax_cents"])),
        "total_cents": int(str(row["total_cents"])),
        "paid_cents": int(str(row["paid_cents"])),
        "credited_cents": int(str(row["credited_cents"])),
        "balance_cents": balance_of(row),
        "source_invoice_id": row["source_invoice_id"],
        "void_reason": row["void_reason"],
        "lines": [line_view(line) for line in lines],
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
        "updated_at": str(row["updated_at"]),
        "updated_by": str(row["updated_by"]),
    }
