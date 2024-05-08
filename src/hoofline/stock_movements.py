"""Stock movement ledger: receipts, issues, waste, adjustments.

Every movement runs inside ``BEGIN IMMEDIATE`` (via
:meth:`Store.transaction`), re-reads on-hand in that transaction,
rejects any movement that would drive on-hand negative, and appends
its audit entry in the same commit. History is never edited.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.stock import (
    _ITEM_SELECT,
    _ITEM_SORTS,
    MAX_QTY_X100,
    _check_transition,
    _item_row_conn,
    _on_hand_conn,
    _stamp,
    get_item,
    round_half_up_div,
)
from hoofline.stock import ITEM_TRANSITIONS as ITEM_TRANSITIONS
from hoofline.stock import MOVEMENT_KINDS as MOVEMENT_KINDS
from hoofline.stock import _audit as _audit
from hoofline.stock import _horse_id as _horse_id
from hoofline.stock import _item_view as _item_view
from hoofline.stock import _qty as _qty
from hoofline.stock import _total as _total
from hoofline.store import Store
from hoofline.validation import optional_text as optional_text
from hoofline.validation import (
    require_actor,
    require_int,
    require_money_cents,
    require_text,
)
from hoofline.validation import require_choice as require_choice


def _movement_view(row: dict[str, object], item_ref: str) -> dict[str, object]:
    qty = int(str(row["qty_x100"]))
    cost = int(str(row["unit_cost_cents"]))
    return {
        "id": int(str(row["id"])),
        "item_ref": item_ref,
        "kind": str(row["kind"]),
        "qty_x100": qty,
        "unit_cost_cents": cost,
        "value_cents": round_half_up_div(qty * cost, 100),
        "at": str(row["at"]),
        "actor": str(row["actor"]),
        "note": row["note"],
        "horse_id": row["horse_id"],
        "plan_id": row["plan_id"],
        "issue_date": row["issue_date"],
    }


def _insert_movement(
    conn: sqlite3.Connection,
    *,
    item: dict[str, object],
    kind: str,
    qty_x100: int,
    unit_cost_cents: int,
    actor: str,
    at: str,
    note: str | None,
    horse_id: int | None = None,
    plan_id: int | None = None,
    issue_date: str | None = None,
) -> dict[str, object]:
    """Insert one signed movement; caller holds BEGIN IMMEDIATE.

    Rejects any movement that would drive on-hand below zero, using
    the on-hand read inside this same transaction.
    """
    item_id = int(str(item["id"]))
    before = _on_hand_conn(conn, item_id)
    after = before + qty_x100
    if after < 0:
        raise ConflictError(
            "stock movement would drive on-hand negative",
            detail=f"{item['ref']}: on-hand {before} x100, movement {qty_x100} x100",
        )
    cur = conn.execute(
        "INSERT INTO stock_movements (item_id, kind, qty_x100, unit_cost_cents,"
        " at, actor, note, horse_id, plan_id, issue_date)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (item_id, kind, qty_x100, unit_cost_cents, at, actor, note,
         horse_id, plan_id, issue_date),
    )
    row = conn.execute(
        "SELECT * FROM stock_movements WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    view = _movement_view(dict(row), str(item["ref"]))
    view["on_hand_x100"] = after
    return view


def receive(
    store: Store,
    *,
    actor: str,
    ref: str,
    qty_x100: int,
    unit_cost_cents: int,
    at: str | None = None,
    note: str | None = None,
) -> dict[str, object]:
    """Receive stock; recompute weighted average cost in x100 space."""
    who, qty = require_actor(actor), _qty(qty_x100, "qty_x100")
    cost = require_money_cents(unit_cost_cents, "unit_cost_cents")
    stamp, clean_note = _stamp(at), optional_text(note, "note")
    with store.transaction() as conn:
        item = _item_row_conn(conn, ref)
        if item["status"] != "active":
            raise ConflictError(
                "discontinued item cannot receive stock",
                detail=f"{item['ref']}: {item['status']} -> receipt",
            )
        old_qty = _on_hand_conn(conn, int(str(item["id"])))
        old_avg = int(str(item["avg_cost_cents"]))
        new_avg = round_half_up_div(old_qty * old_avg + qty * cost, old_qty + qty)
        view = _insert_movement(
            conn, item=item, kind="receipt", qty_x100=qty,
            unit_cost_cents=cost, actor=who, at=stamp, note=clean_note,
        )
        conn.execute(
            "UPDATE stock_items SET avg_cost_cents = ?, updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (new_avg, stamp, who, int(str(item["id"]))),
        )
        _audit(conn, who, "stock.receive", "stock_item", str(item["ref"]),
               {"qty_x100": qty, "unit_cost_cents": cost,
                "avg_cost_cents": new_avg}, stamp)
    view["avg_cost_cents"] = new_avg
    return view


def _outbound(
    store: Store,
    *,
    kind: str,
    actor: str,
    ref: str,
    qty_x100: int,
    at: str | None,
    note: str | None,
    horse_id: int | None,
) -> dict[str, object]:
    who, qty = require_actor(actor), _qty(qty_x100, "qty_x100")
    stamp, clean_note = _stamp(at), optional_text(note, "note")
    horse = _horse_id(horse_id) if horse_id is not None else None
    with store.transaction() as conn:
        item = _item_row_conn(conn, ref)
        view = _insert_movement(
            conn, item=item, kind=kind, qty_x100=-qty,
            unit_cost_cents=int(str(item["avg_cost_cents"])),
            actor=who, at=stamp, note=clean_note, horse_id=horse,
        )
        _audit(conn, who, f"stock.{kind}", "stock_item", str(item["ref"]),
               {"qty_x100": -qty, "horse_id": horse}, stamp)
    return view


def issue(
    store: Store, *, actor: str, ref: str, qty_x100: int,
    at: str | None = None, note: str | None = None, horse_id: int | None = None,
) -> dict[str, object]:
    """Issue stock out (feeding); valued at current average cost."""
    return _outbound(store, kind="issue", actor=actor, ref=ref,
                     qty_x100=qty_x100, at=at, note=note, horse_id=horse_id)


def waste(
    store: Store, *, actor: str, ref: str, qty_x100: int,
    at: str | None = None, note: str | None = None,
) -> dict[str, object]:
    """Record spoilage/waste out of stock; a note is required."""
    if note is None:
        raise ValidationError("waste requires a note explaining the loss")
    return _outbound(store, kind="waste", actor=actor, ref=ref,
                     qty_x100=qty_x100, at=at, note=note, horse_id=None)


def adjust(
    store: Store, *, actor: str, ref: str, delta_x100: int,
    note: str, at: str | None = None,
) -> dict[str, object]:
    """Signed correction movement; zero and unexplained are rejected."""
    who = require_actor(actor)
    delta = require_int(delta_x100, "delta_x100",
                        minimum=-MAX_QTY_X100, maximum=MAX_QTY_X100)
    if delta == 0:
        raise ValidationError("delta_x100 must not be zero")
    stamp, clean_note = _stamp(at), require_text(note, "note")
    with store.transaction() as conn:
        item = _item_row_conn(conn, ref)
        view = _insert_movement(
            conn, item=item, kind="adjustment", qty_x100=delta,
            unit_cost_cents=int(str(item["avg_cost_cents"])),
            actor=who, at=stamp, note=clean_note,
        )
        _audit(conn, who, "stock.adjust", "stock_item", str(item["ref"]),
               {"delta_x100": delta}, stamp)
    return view


def discontinue_item(store: Store, *, actor: str, ref: str) -> dict[str, object]:
    """Move an item active -> discontinued; receipts then conflict."""
    who, stamp = require_actor(actor), utc_now_iso()
    with store.transaction() as conn:
        item = _item_row_conn(conn, ref)
        _check_transition(ITEM_TRANSITIONS, "stock item",
                          str(item["status"]), "discontinued")
        conn.execute(
            "UPDATE stock_items SET status = 'discontinued', updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (stamp, who, int(str(item["id"]))),
        )
        _audit(conn, who, "stock.item.discontinue", "stock_item",
               str(item["ref"]),
               {"from": str(item["status"]), "to": "discontinued"}, stamp)
        row = _item_row_conn(conn, str(item["ref"]))
        on_hand = _on_hand_conn(conn, int(str(item["id"])))
    return _item_view(row, on_hand)


def on_hand(store: Store, ref: str) -> dict[str, object]:
    """Current balance for one item: qty, average cost, USD value."""
    item = get_item(store, ref)
    return {
        "ref": item["ref"],
        "name": item["name"],
        "unit": item["unit"],
        "status": item["status"],
        "on_hand_x100": item["on_hand_x100"],
        "reorder_level_x100": item["reorder_level_x100"],
        "avg_cost_cents": item["avg_cost_cents"],
        "value_cents": item["value_cents"],
        "needs_reorder": item["needs_reorder"],
    }


def reorder_list(
    store: Store, *, page: Page, sort: str = "name"
) -> dict[str, object]:
    """Active items at or below reorder level (equality counts)."""
    field, descending = require_sort(sort, tuple(_ITEM_SORTS))
    direction = "DESC" if descending else "ASC"
    where = (
        " WHERE i.status = 'active'"
        " AND COALESCE((SELECT SUM(m.qty_x100) FROM stock_movements m"
        " WHERE m.item_id = i.id), 0) <= i.reorder_level_x100"
    )
    rows = store.query(
        _ITEM_SELECT + where
        + f" GROUP BY i.id ORDER BY {_ITEM_SORTS[field]} {direction}, i.id"
        " LIMIT ? OFFSET ?",
        (page.limit, page.offset),
    )
    views = [_item_view(r, int(str(r["on_hand_x100"]))) for r in rows]
    return page_of(views, _total(store, f"stock_items i{where}"), page)


_MOVEMENT_SORTS = {"at": "m.at", "id": "m.id", "qty": "m.qty_x100", "kind": "m.kind"}


def list_movements(
    store: Store,
    *,
    ref: str,
    page: Page,
    sort: str = "-id",
    kind: str | None = None,
) -> dict[str, object]:
    """Paged movement history for one item, newest first by default."""
    item = get_item(store, ref)
    field, descending = require_sort(sort, tuple(_MOVEMENT_SORTS))
    clauses, params = ["m.item_id = ?"], [item["id"]]
    if kind is not None:
        clauses.append("m.kind = ?")
        params.append(require_choice(kind, "kind", MOVEMENT_KINDS))
    where = " WHERE " + " AND ".join(clauses)
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT m.* FROM stock_movements m{where}"
        f" ORDER BY {_MOVEMENT_SORTS[field]} {direction}, m.id DESC"
        " LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    views = [_movement_view(r, str(item["ref"])) for r in rows]
    total = _total(store, f"stock_movements m{where}", tuple(params))
    return page_of(views, total, page)
