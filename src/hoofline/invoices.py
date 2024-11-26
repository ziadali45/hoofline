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

from hoofline.billing_common import (
    MAX_CENTS,
    MAX_QTY_X100,
    audit,
    balance_of,
    clean_code,
    clean_contract_id,
    clean_period,
    invoice_row,
    line_amounts,
    owner_row,
    resolve_terms_days,
)
from hoofline.errors import ConflictError, ValidationError
from hoofline.pricing import price_at_conn
from hoofline.records import new_reference, utc_now_iso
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
            invoice_id,
            clean.code,
            clean.description,
            clean.qty_x100,
            clean.unit_cents,
            clean.discount_bp,
            discount,
            clean.tax_bp,
            amount,
            tax,
            clean.contract_id,
            stamp,
            actor,
            stamp,
            actor,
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


def create_invoice_conn(
    conn: sqlite3.Connection,
    *,
    actor: str,
    owner_id: int,
    contract_id: int | None,
    kind: str,
    period_start: str,
    period_end: str,
    lines: list[LineInput],
    terms_days: int | None,
    generation_key: str | None = None,
    source_invoice_id: int | None = None,
) -> dict[str, object]:
    """Create a draft invoice plus lines inside a caller's transaction."""
    owner_row(conn, owner_id)
    start, end, _, _ = clean_period(period_start, period_end)
    if kind not in ("livery", "manual", "late_fee"):
        raise ValidationError("kind must be livery, manual, or late_fee", detail=kind)
    if not lines:
        raise ValidationError("invoice needs at least one line")
    terms = resolve_terms_days(conn, terms_days) if terms_days is not None else None
    stamp = utc_now_iso()
    ref = new_reference("INV")
    cur = conn.execute(
        "INSERT INTO invoices (ref, owner_id, contract_id, kind, period_start, period_end,"
        " terms_days, status, generation_key, source_invoice_id,"
        " created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?)",
        (
            ref,
            owner_id,
            clean_contract_id(contract_id),
            kind,
            start,
            end,
            terms,
            generation_key,
            source_invoice_id,
            stamp,
            actor,
            stamp,
            actor,
        ),
    )
    assert cur.lastrowid is not None
    invoice_id = int(cur.lastrowid)
    for line in lines:
        insert_line_conn(conn, invoice_id, line, actor, stamp)
    recompute_totals_conn(conn, invoice_id)
    audit(
        conn,
        actor,
        "invoice.create",
        "invoice",
        ref,
        {"owner_id": owner_id, "kind": kind, "lines": len(lines)},
        stamp,
    )
    return invoice_row(conn, ref)


def create_invoice(
    store: Store,
    *,
    actor: str,
    owner_id: int,
    period_start: str,
    period_end: str,
    lines: list[LineInput],
    contract_id: int | None = None,
    terms_days: int | None = None,
) -> dict[str, object]:
    """Create a manual draft invoice; terms resolve at issue if unset."""
    who = require_actor(actor)
    with store.transaction() as conn:
        row = create_invoice_conn(
            conn,
            actor=who,
            owner_id=owner_id,
            contract_id=contract_id,
            kind="manual",
            period_start=period_start,
            period_end=period_end,
            lines=lines,
            terms_days=terms_days,
        )
        return view_conn(conn, row)


def add_line(store: Store, *, actor: str, invoice_ref: str, line: LineInput) -> dict[str, object]:
    """Append a line to a draft invoice and recompute its totals."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = invoice_row(conn, invoice_ref)
        if row["status"] != "draft":
            raise ConflictError(
                "lines can only be added to a draft invoice",
                detail=f"{invoice_ref} is {row['status']}",
            )
        insert_line_conn(conn, int(str(row["id"])), line, who, stamp)
        recompute_totals_conn(conn, int(str(row["id"])))
        audit(
            conn,
            who,
            "invoice.line.add",
            "invoice",
            invoice_ref,
            {"code": clean_code(line.code)},
            stamp,
        )
        return view_conn(conn, invoice_row(conn, invoice_ref))


def add_price_line(
    store: Store,
    *,
    actor: str,
    invoice_ref: str,
    code: str,
    qty_x100: int,
    on_date: str,
    discount_bp: int = 0,
    description: str | None = None,
) -> dict[str, object]:
    """Add a line priced from the price list in force on ``on_date``.

    Unit cents and tax bp are copied from the price row onto the
    line, so later price changes never move an existing invoice.
    """
    who = require_actor(actor)
    day = parse_iso_date(on_date, "on_date")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = invoice_row(conn, invoice_ref)
        if row["status"] != "draft":
            raise ConflictError(
                "lines can only be added to a draft invoice",
                detail=f"{invoice_ref} is {row['status']}",
            )
        price = price_at_conn(conn, code, day)
        line = LineInput(
            code=str(price["code"]),
            description=description if description is not None else str(price["description"]),
            qty_x100=qty_x100,
            unit_cents=int(str(price["unit_cents"])),
            tax_bp=int(str(price["tax_bp"])),
            discount_bp=discount_bp,
            contract_id=row["contract_id"] if isinstance(row["contract_id"], int) else None,
        )
        insert_line_conn(conn, int(str(row["id"])), line, who, stamp)
        recompute_totals_conn(conn, int(str(row["id"])))
        audit(
            conn,
            who,
            "invoice.line.add_price",
            "invoice",
            invoice_ref,
            {"code": line.code, "on_date": day},
            stamp,
        )
        return view_conn(conn, invoice_row(conn, invoice_ref))
