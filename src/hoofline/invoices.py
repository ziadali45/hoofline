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
