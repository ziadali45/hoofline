"""Price list (migration 30): versioned unit prices in USD cents.

A price is identified by (code, effective_from). Setting a price
never edits history: a change is a new row with a later effective
date, and the price in force on a date is the newest active row
effective on or before it. Tax is stored as basis points on the
price and copied onto invoice lines when they are created.
"""

from __future__ import annotations

import sqlite3

from hoofline.billing_common import MAX_CENTS, audit, clean_code
from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_int, require_text


def price_view(row: dict[str, object]) -> dict[str, object]:
    """Public projection of one price_list row."""
    return {
        "id": int(str(row["id"])),
        "code": str(row["code"]),
        "description": str(row["description"]),
        "unit_cents": int(str(row["unit_cents"])),
        "tax_bp": int(str(row["tax_bp"])),
        "active": bool(int(str(row["active"]))),
        "effective_from": str(row["effective_from"]),
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
        "updated_at": str(row["updated_at"]),
        "updated_by": str(row["updated_by"]),
    }


def _price_row(conn: sqlite3.Connection, price_id: int) -> dict[str, object]:
    row = conn.execute("SELECT * FROM price_list WHERE id = ?", (price_id,)).fetchone()
    if row is None:
        raise NotFoundError("price not found", detail=str(price_id))
    return dict(row)
