"""Lesson types (migration 46): duration, price, rider cap, tax.

``set`` upserts by code. Changing a type never rewrites booked
lessons, which carry their own price/tax/duration snapshots.
"""

from __future__ import annotations

from hoofline.lesson_common import (
    MAX_DURATION_MIN,
    MAX_RIDERS_LIMIT,
    MIN_DURATION_MIN,
    audit,
    fetch_type,
    paged,
    total,
    type_code,
    type_view,
)
from hoofline.records import Page, page_of, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    require_actor,
    require_int,
    require_money_cents,
    require_text,
)


def set_lesson_type(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    duration_min: int,
    price_cents: int,
    max_riders: int,
    tax_bp: int,
) -> dict[str, object]:
    """Create or update the type with this code, audited either way."""
    who = require_actor(actor)
    clean_code = type_code(code)
    clean_name = require_text(name, "name", max_length=120)
    duration = require_int(
        duration_min, "duration_min", minimum=MIN_DURATION_MIN, maximum=MAX_DURATION_MIN
    )
    price = require_money_cents(price_cents, "price_cents")
    riders = require_int(max_riders, "max_riders", minimum=1, maximum=MAX_RIDERS_LIMIT)
    tax = require_int(tax_bp, "tax_bp", minimum=0, maximum=10000)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO lesson_types (code, name, duration_min, price_cents, max_riders,"
            " tax_bp, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(code) DO UPDATE SET name = excluded.name,"
            " duration_min = excluded.duration_min, price_cents = excluded.price_cents,"
            " max_riders = excluded.max_riders, tax_bp = excluded.tax_bp,"
            " updated_at = excluded.updated_at, updated_by = excluded.updated_by",
            (clean_code, clean_name, duration, price, riders, tax, stamp, who, stamp, who),
        )
        audit(conn, who, "lesson_type.set", clean_code, {"price_cents": price}, stamp)
        row = fetch_type(conn, clean_code)
    return type_view(row)


def get_lesson_type(store: Store, code: str) -> dict[str, object]:
    with store.transaction() as conn:
        return type_view(fetch_type(conn, code))


_SORTS = {
    "code": "code",
    "name": "name",
    "duration_min": "duration_min",
    "price_cents": "price_cents",
}


def list_lesson_types(
    store: Store, *, page: Page, sort: str = "code"
) -> dict[str, object]:
    rows = paged(
        store,
        select="SELECT *",
        from_where="lesson_types",
        params=(),
        order="id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    return page_of([type_view(r) for r in rows], total(store, "lesson_types"), page)
