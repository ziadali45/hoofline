"""Stock items and shared stock helpers (migrations 35-39, group 6).

Quantities are integers in hundredths of the item unit (``*_x100``);
money is integer USD cents per whole unit. On-hand is always the sum
of signed movements (see :mod:`hoofline.stock_movements`) and may
never go negative. ``horse_id`` values elsewhere in this group are
plain positive integer references: the horses domain lands in a
parallel migration block, so nothing here foreign-keys to a table
that may not exist yet.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import parse_iso_datetime as _parse_stamp
from hoofline.validation import (
    require_actor,
    require_int,
    require_text,
)
from hoofline.validation import require_choice as _choice

ITEM_KINDS = ("feed", "hay", "bedding", "supplement")
ITEM_UNITS = ("kg", "bale", "bag", "scoop")
ITEM_STATUSES = ("active", "discontinued")
MOVEMENT_KINDS = ("receipt", "issue", "waste", "adjustment")
PLAN_STATUSES = ("draft", "active", "superseded")

# Explicit state machines: any pair not listed is a ConflictError.
ITEM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("discontinued",),
    "discontinued": (),
}
PLAN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active",),
    "active": ("superseded",),
    "superseded": (),
}

MAX_QTY_X100 = 100_000_000
MAX_MEALS_PER_DAY = 12


def round_half_up_div(numerator: int, denominator: int) -> int:
    """Integer ``round(numerator / denominator)`` with halves up.

    Sign-symmetric so a credit of the same magnitude rounds the same
    way as the charge it reverses.
    """
    require_int(numerator, "numerator")
    require_int(denominator, "denominator", minimum=1)
    if numerator >= 0:
        return (2 * numerator + denominator) // (2 * denominator)
    return -round_half_up_div(-numerator, denominator)


def _qty(value: int, field: str, *, minimum: int = 1) -> int:
    return require_int(value, field, minimum=minimum, maximum=MAX_QTY_X100)


def _horse_id(value: int) -> int:
    return require_int(value, "horse_id", minimum=1)


def _stamp(at: str | None) -> str:
    return _parse_stamp(at, "at") if at is not None else utc_now_iso()


def _check_transition(
    table: dict[str, tuple[str, ...]], entity: str, current: str, target: str
) -> None:
    if target not in table.get(current, ()):
        raise ConflictError(
            f"{entity} cannot move from {current} to {target}",
            detail=f"{current} -> {target}",
        )


def _on_hand_conn(conn: sqlite3.Connection, item_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(qty_x100), 0) FROM stock_movements WHERE item_id = ?",
        (item_id,),
    ).fetchone()
    return int(row[0])


def _item_row_conn(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "item ref", max_length=20)
    row = conn.execute("SELECT * FROM stock_items WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("stock item not found", detail=cleaned)
    return dict(row)


def _audit(
    conn: sqlite3.Connection, actor: str, action: str, entity_type: str,
    entity_id: str, detail: dict[str, object], stamp: str,
) -> None:
    append_audit(conn, actor=actor, action=action, entity_type=entity_type,
                 entity_id=entity_id, detail=detail, at=stamp)


def _item_view(row: dict[str, object], on_hand_x100: int) -> dict[str, object]:
    avg = int(str(row["avg_cost_cents"]))
    reorder = int(str(row["reorder_level_x100"]))
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "name": str(row["name"]),
        "kind": str(row["kind"]),
        "unit": str(row["unit"]),
        "status": str(row["status"]),
        "reorder_level_x100": reorder,
        "on_hand_x100": on_hand_x100,
        "avg_cost_cents": avg,
        "value_cents": round_half_up_div(on_hand_x100 * avg, 100),
        "needs_reorder": row["status"] == "active" and on_hand_x100 <= reorder,
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
        "updated_at": str(row["updated_at"]),
        "updated_by": str(row["updated_by"]),
    }


def add_item(
    store: Store,
    *,
    actor: str,
    name: str,
    kind: str,
    unit: str,
    reorder_level_x100: int,
) -> dict[str, object]:
    """Create an active stock item with a fresh ``STK-`` reference."""
    who = require_actor(actor)
    clean_name = require_text(name, "name", max_length=120)
    clean_kind = _choice(kind, "kind", ITEM_KINDS)
    clean_unit = _choice(unit, "unit", ITEM_UNITS)
    reorder = _qty(reorder_level_x100, "reorder_level_x100", minimum=0)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        clash = conn.execute(
            "SELECT ref FROM stock_items WHERE name = ? AND kind = ?",
            (clean_name, clean_kind),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                "stock item with this name and kind already exists",
                detail=str(clash[0]),
            )
        ref = new_reference("STK")
        cur = conn.execute(
            "INSERT INTO stock_items (ref, name, kind, unit, reorder_level_x100,"
            " avg_cost_cents, status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, 0, 'active', ?, ?, ?, ?)",
            (ref, clean_name, clean_kind, clean_unit, reorder, stamp, who, stamp, who),
        )
        _audit(conn, who, "stock.item.add", "stock_item", ref,
               {"name": clean_name, "kind": clean_kind, "unit": clean_unit}, stamp)
        row = _item_row_conn(conn, ref)
        assert cur.lastrowid is not None
    return _item_view(row, 0)


_ITEM_SORTS = {
    "ref": "i.ref",
    "name": "i.name",
    "kind": "i.kind",
    "status": "i.status",
    "on_hand": "on_hand_x100",
    "reorder_level": "i.reorder_level_x100",
    "created_at": "i.created_at",
}
_ITEM_SELECT = (
    "SELECT i.*, COALESCE(SUM(m.qty_x100), 0) AS on_hand_x100"
    " FROM stock_items i LEFT JOIN stock_movements m ON m.item_id = i.id"
)


def get_item(store: Store, ref: str) -> dict[str, object]:
    """One item by reference, with live on-hand and valuation."""
    cleaned = require_text(ref, "item ref", max_length=20)
    row = store.query_one(_ITEM_SELECT + " WHERE i.ref = ? GROUP BY i.id", (cleaned,))
    if row is None:
        raise NotFoundError("stock item not found", detail=cleaned)
    return _item_view(row, int(str(row["on_hand_x100"])))


def _total(store: Store, from_where: str, params: tuple[object, ...] = ()) -> int:
    row = store.query_one(f"SELECT COUNT(*) AS n FROM {from_where}", params)
    return int(str(row["n"])) if row else 0


def list_items(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    kind: str | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """Paged items; optional exact kind/status filters, allow-list sort."""
    field, descending = require_sort(sort, tuple(_ITEM_SORTS))
    clauses: list[str] = []
    params: list[object] = []
    if kind is not None:
        clauses.append("i.kind = ?")
        params.append(_choice(kind, "kind", ITEM_KINDS))
    if status is not None:
        clauses.append("i.status = ?")
        params.append(_choice(status, "status", ITEM_STATUSES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        _ITEM_SELECT + where + f" GROUP BY i.id ORDER BY {_ITEM_SORTS[field]} {direction}, i.id"
        " LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    views = [_item_view(r, int(str(r["on_hand_x100"]))) for r in rows]
    return page_of(views, _total(store, f"stock_items i{where}", tuple(params)), page)
