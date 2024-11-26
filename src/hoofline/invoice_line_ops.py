"""Adding lines to draft invoices, explicit or priced from the list.

Split from :mod:`hoofline.invoices` (creation and totals) to keep
each module small. Lines can only be added to drafts; totals are
recomputed from lines in the same transaction.
"""

from __future__ import annotations

from hoofline.billing_common import audit, clean_code, invoice_row
from hoofline.errors import ConflictError
from hoofline.invoices import (
    LineInput,
    insert_line_conn,
    recompute_totals_conn,
    view_conn,
)
from hoofline.pricing import price_at_conn
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor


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
