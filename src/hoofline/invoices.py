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


def _clean_line(line: LineInput) -> LineInput:
    qty = require_int(line.qty_x100, "qty_x100", minimum=-MAX_QTY_X100, maximum=MAX_QTY_X100)
    if qty == 0:
        raise ValidationError("qty_x100 must not be zero")
    return LineInput(
        code=clean_code(line.code),
        description=require_text(line.description, "description", max_length=200),
        qty_x100=qty,
        unit_cents=require_int(line.unit_cents, "unit_cents", minimum=0, maximum=MAX_CENTS),
        tax_bp=require_int(line.tax_bp, "tax_bp", minimum=0, maximum=10000),
        discount_bp=require_int(line.discount_bp, "discount_bp", minimum=0, maximum=10000),
        contract_id=clean_contract_id(line.contract_id),
    )


def insert_line_conn(
    conn: sqlite3.Connection, invoice_id: int, line: LineInput, actor: str, stamp: str
) -> int:
    """Insert one validated line with derived amounts; returns line id."""
    clean = _clean_line(line)
    amount, discount, tax = line_amounts(
        clean.qty_x100, clean.unit_cents, clean.discount_bp, clean.tax_bp
    )
    cur = conn.execute(
        "INSERT INTO invoice_lines (invoice_id, code, description, qty_x100, unit_cents,"
        " discount_bp, discount_cents, tax_bp, amount_cents, tax_cents, contract_id,"
        " created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            invoice_id, clean.code, clean.description, clean.qty_x100, clean.unit_cents,
            clean.discount_bp, discount, clean.tax_bp, amount, tax, clean.contract_id,
            stamp, actor, stamp, actor,
        ),
    )
    assert cur.lastrowid is not None
    return int(cur.lastrowid)


def recompute_totals_conn(conn: sqlite3.Connection, invoice_id: int) -> None:
    """Totals are sums of line amounts/taxes, in the same transaction."""
    conn.execute(
        "UPDATE invoices SET subtotal_cents = (SELECT COALESCE(SUM(amount_cents), 0)"
        " FROM invoice_lines WHERE invoice_id = ?),"
        " tax_cents = (SELECT COALESCE(SUM(tax_cents), 0)"
        " FROM invoice_lines WHERE invoice_id = ?),"
        " total_cents = (SELECT COALESCE(SUM(amount_cents + tax_cents), 0)"
        " FROM invoice_lines WHERE invoice_id = ?) WHERE id = ?",
        (invoice_id, invoice_id, invoice_id, invoice_id),
    )


def lines_conn(conn: sqlite3.Connection, invoice_id: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT * FROM invoice_lines WHERE invoice_id = ? ORDER BY id", (invoice_id,)
    ).fetchall()
    return [dict(row) for row in rows]


def view_conn(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    return invoice_view(row, lines_conn(conn, int(str(row["id"]))))
