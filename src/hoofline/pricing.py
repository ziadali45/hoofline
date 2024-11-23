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


def set_price(
    store: Store,
    *,
    actor: str,
    code: str,
    description: str,
    unit_cents: int,
    tax_bp: int,
    effective_from: str,
) -> dict[str, object]:
    """Add a price version; same code+date again is a conflict."""
    who = require_actor(actor)
    clean = clean_code(code)
    desc = require_text(description, "description", max_length=200)
    unit = require_int(unit_cents, "unit_cents", minimum=0, maximum=MAX_CENTS)
    tax = require_int(tax_bp, "tax_bp", minimum=0, maximum=10000)
    effective = parse_iso_date(effective_from, "effective_from")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        clash = conn.execute(
            "SELECT id FROM price_list WHERE code = ? AND effective_from = ?",
            (clean, effective),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                "price already set for code on effective date",
                detail=f"{clean}@{effective}",
            )
        cur = conn.execute(
            "INSERT INTO price_list (code, description, unit_cents, tax_bp, active,"
            " effective_from, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
            (clean, desc, unit, tax, effective, stamp, who, stamp, who),
        )
        assert cur.lastrowid is not None
        audit(
            conn, who, "price.set", "price", clean,
            {"unit_cents": unit, "tax_bp": tax, "effective_from": effective}, stamp,
        )
        row = _price_row(conn, int(cur.lastrowid))
    return price_view(row)


def price_at_conn(
    conn: sqlite3.Connection, code: str, on_date: str
) -> dict[str, object]:
    """Price in force on a date, inside a caller's transaction."""
    clean = clean_code(code)
    day = parse_iso_date(on_date, "on_date")
    row = conn.execute(
        "SELECT * FROM price_list WHERE code = ? AND active = 1"
        " AND effective_from <= ? ORDER BY effective_from DESC, id DESC LIMIT 1",
        (clean, day),
    ).fetchone()
    if row is None:
        raise NotFoundError("no active price for code on date", detail=f"{clean}@{day}")
    return dict(row)


def get_price(store: Store, code: str, *, on_date: str) -> dict[str, object]:
    """Price in force for ``code`` on ``on_date`` (explicit, no today)."""
    clean = clean_code(code)
    day = parse_iso_date(on_date, "on_date")
    row = store.query_one(
        "SELECT * FROM price_list WHERE code = ? AND active = 1"
        " AND effective_from <= ? ORDER BY effective_from DESC, id DESC LIMIT 1",
        (clean, day),
    )
    if row is None:
        raise NotFoundError("no active price for code on date", detail=f"{clean}@{day}")
    return price_view(row)


def deactivate_price(
    store: Store, *, actor: str, code: str, effective_from: str
) -> dict[str, object]:
    """Retire one price version; it stays queryable in list output."""
    who = require_actor(actor)
    clean = clean_code(code)
    effective = parse_iso_date(effective_from, "effective_from")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM price_list WHERE code = ? AND effective_from = ?",
            (clean, effective),
        ).fetchone()
        if row is None:
            raise NotFoundError("price not found", detail=f"{clean}@{effective}")
        if int(row["active"]) == 0:
            raise ConflictError("price already inactive", detail=f"{clean}@{effective}")
        conn.execute(
            "UPDATE price_list SET active = 0, updated_at = ?, updated_by = ? WHERE id = ?",
            (stamp, who, int(row["id"])),
        )
        audit(conn, who, "price.deactivate", "price", clean,
              {"effective_from": effective}, stamp)
        updated = _price_row(conn, int(row["id"]))
    return price_view(updated)


_PRICE_SORTS = {
    "code": "code",
    "effective_from": "effective_from",
    "unit_cents": "unit_cents",
    "tax_bp": "tax_bp",
    "created_at": "created_at",
}


def list_prices(
    store: Store,
    *,
    page: Page,
    sort: str = "code",
    code: str | None = None,
    active: bool | None = None,
) -> dict[str, object]:
    """Paged price versions; exact code/active filters, allow-list sort."""
    field, descending = require_sort(sort, tuple(_PRICE_SORTS))
    clauses: list[str] = []
    params: list[object] = []
    if code is not None:
        clauses.append("code = ?")
        params.append(clean_code(code))
    if active is not None:
        if not isinstance(active, bool):
            raise ConflictError("active filter must be boolean", detail=repr(active))
        clauses.append("active = ?")
        params.append(1 if active else 0)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT * FROM price_list{where}"
        f" ORDER BY {_PRICE_SORTS[field]} {direction}, id LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    total_row = store.query_one(f"SELECT COUNT(*) AS n FROM price_list{where}", tuple(params))
    total = int(str(total_row["n"])) if total_row else 0
    return page_of([price_view(row) for row in rows], total, page)
