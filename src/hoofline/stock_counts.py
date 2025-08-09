"""Stock counts and aggregate stock metrics.

A count records expected quantity and variance; a non-zero variance
creates an adjustment movement instead of editing history. Metrics
feed the health report's ``stock`` check and ``metrics.stock`` block.
"""

from __future__ import annotations

from hoofline.records import Page, page_of, require_sort
from hoofline.stock import (
    _ITEM_SELECT,
    _item_row_conn,
    _item_view,
    _on_hand_conn,
    _qty,
    _stamp,
    _total,
    get_item,
)
from hoofline.stock_movements import _insert_movement
from hoofline.store import Store
from hoofline.store import audit_entry as _audit
from hoofline.validation import optional_text, require_actor


def _count_view(row: dict[str, object], item_ref: str) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "item_ref": item_ref,
        "counted_qty_x100": int(str(row["counted_qty_x100"])),
        "expected_qty_x100": int(str(row["expected_qty_x100"])),
        "variance_x100": int(str(row["variance_x100"])),
        "at": str(row["at"]),
        "actor": str(row["actor"]),
        "note": row["note"],
    }


def count_stock(
    store: Store,
    *,
    actor: str,
    ref: str,
    counted_qty_x100: int,
    at: str | None = None,
    note: str | None = None,
) -> dict[str, object]:
    """Record a physical count; variance becomes an adjustment movement."""
    who = require_actor(actor)
    counted = _qty(counted_qty_x100, "counted_qty_x100", minimum=0)
    stamp, clean_note = _stamp(at), optional_text(note, "note")
    with store.transaction() as conn:
        item = _item_row_conn(conn, ref)
        expected = _on_hand_conn(conn, int(str(item["id"])))
        variance = counted - expected
        cur = conn.execute(
            "INSERT INTO stock_counts (item_id, counted_qty_x100,"
            " expected_qty_x100, variance_x100, at, actor, note)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (int(str(item["id"])), counted, expected, variance, stamp, who, clean_note),
        )
        movement_id: object = None
        if variance != 0:
            view = _insert_movement(
                conn,
                item=item,
                kind="adjustment",
                qty_x100=variance,
                unit_cost_cents=int(str(item["avg_cost_cents"])),
                actor=who,
                at=stamp,
                note=clean_note or "stock count variance",
            )
            movement_id = view["id"]
        _audit(
            conn,
            who,
            "stock.count",
            "stock_item",
            str(item["ref"]),
            {"counted_x100": counted, "expected_x100": expected, "variance_x100": variance},
            stamp,
        )
        row = dict(
            conn.execute("SELECT * FROM stock_counts WHERE id = ?", (cur.lastrowid,)).fetchone()
        )
    result = _count_view(row, str(item["ref"]))
    result["movement_id"] = movement_id
    result["on_hand_x100"] = counted
    return result


def list_counts(store: Store, *, ref: str, page: Page, sort: str = "-id") -> dict[str, object]:
    """Paged stock-count history for one item."""
    item = get_item(store, ref)
    field, descending = require_sort(sort, ("id", "at", "variance"))
    columns = {"id": "id", "at": "at", "variance": "variance_x100"}
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT * FROM stock_counts WHERE item_id = ?"
        f" ORDER BY {columns[field]} {direction}, id DESC LIMIT ? OFFSET ?",
        (item["id"], page.limit, page.offset),
    )
    views = [_count_view(r, str(item["ref"])) for r in rows]
    total = _total(store, "stock_counts WHERE item_id = ?", (item["id"],))
    return page_of(views, total, page)


def stock_metrics(store: Store) -> dict[str, object]:
    """Aggregate stock counters for health/metrics reporting."""
    rows = store.query(_ITEM_SELECT + " GROUP BY i.id")
    items = [_item_view(r, int(str(r["on_hand_x100"]))) for r in rows]
    return {
        "items_total": _total(store, "stock_items"),
        "items_active": _total(store, "stock_items WHERE status = 'active'"),
        "items_discontinued": _total(store, "stock_items WHERE status = 'discontinued'"),
        "reorder_count": _total(
            store,
            "stock_items i WHERE i.status = 'active' AND COALESCE("
            "(SELECT SUM(m.qty_x100) FROM stock_movements m"
            " WHERE m.item_id = i.id), 0) <= i.reorder_level_x100",
        ),
        "movements_total": _total(store, "stock_movements"),
        "plans_active": _total(store, "feed_plans WHERE status = 'active'"),
        "counts_total": _total(store, "stock_counts"),
        "on_hand_value_cents": sum(int(str(i["value_cents"])) for i in items),
        "negative_on_hand_items": _total(
            store,
            "stock_items i WHERE COALESCE((SELECT SUM(m.qty_x100)"
            " FROM stock_movements m WHERE m.item_id = i.id), 0) < 0",
        ),
    }
