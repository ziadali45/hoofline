"""Feed, hay, and bedding stock: items, movements, plans, counts.

Quantities are integers in hundredths of the item unit (``*_x100``);
money is integer USD cents per whole unit. On-hand is always the sum
of signed movements and may never go negative: every stock movement
runs inside ``BEGIN IMMEDIATE`` (via :meth:`Store.transaction`),
re-reads on-hand in that transaction, and appends its audit entry in
the same commit. History is never edited: a stock count that finds a
variance writes an ``adjustment`` movement instead of rewriting rows.

``horse_id`` is a plain positive integer reference. The horses domain
lands in a parallel migration block, so this module deliberately does
not foreign-key to a table that may not exist yet; the yard validates
the horse exists at the layer that owns horses.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)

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
    return parse_iso_datetime(at, "at") if at is not None else utc_now_iso()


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
    clean_kind = require_choice(kind, "kind", ITEM_KINDS)
    clean_unit = require_choice(unit, "unit", ITEM_UNITS)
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
        append_audit(
            conn,
            actor=who,
            action="stock.item.add",
            entity_type="stock_item",
            entity_id=ref,
            detail={"name": clean_name, "kind": clean_kind, "unit": clean_unit},
            at=stamp,
        )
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
        params.append(require_choice(kind, "kind", ITEM_KINDS))
    if status is not None:
        clauses.append("i.status = ?")
        params.append(require_choice(status, "status", ITEM_STATUSES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        _ITEM_SELECT + where + f" GROUP BY i.id ORDER BY {_ITEM_SORTS[field]} {direction}, i.id"
        " LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    views = [_item_view(r, int(str(r["on_hand_x100"]))) for r in rows]
    return page_of(views, _total(store, f"stock_items i{where}", tuple(params)), page)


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
        append_audit(
            conn, actor=who, action="stock.receive", entity_type="stock_item",
            entity_id=str(item["ref"]),
            detail={"qty_x100": qty, "unit_cost_cents": cost, "avg_cost_cents": new_avg},
            at=stamp,
        )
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
        append_audit(
            conn, actor=who, action=f"stock.{kind}", entity_type="stock_item",
            entity_id=str(item["ref"]),
            detail={"qty_x100": -qty, "horse_id": horse}, at=stamp,
        )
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
        append_audit(
            conn, actor=who, action="stock.adjust", entity_type="stock_item",
            entity_id=str(item["ref"]), detail={"delta_x100": delta}, at=stamp,
        )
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
        append_audit(
            conn, actor=who, action="stock.item.discontinue",
            entity_type="stock_item", entity_id=str(item["ref"]),
            detail={"from": str(item["status"]), "to": "discontinued"}, at=stamp,
        )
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


PlanItemInput = tuple[str, int, int]


def _plan_view_conn(conn: sqlite3.Connection, plan_id: int) -> dict[str, object]:
    row = conn.execute("SELECT * FROM feed_plans WHERE id = ?", (plan_id,)).fetchone()
    if row is None:
        raise NotFoundError("feed plan not found", detail=str(plan_id))
    plan = dict(row)
    items = conn.execute(
        "SELECT i.ref AS item_ref, i.name, i.unit, p.qty_per_day_x100,"
        " p.meals_per_day FROM feed_plan_items p"
        " JOIN stock_items i ON i.id = p.item_id"
        " WHERE p.plan_id = ? ORDER BY i.name",
        (plan_id,),
    ).fetchall()
    return {
        "id": int(str(plan["id"])),
        "ref": str(plan["ref"]),
        "horse_id": int(str(plan["horse_id"])),
        "effective_from": str(plan["effective_from"]),
        "status": str(plan["status"]),
        "items": [dict(item) for item in items],
        "created_at": str(plan["created_at"]),
        "created_by": str(plan["created_by"]),
        "updated_at": str(plan["updated_at"]),
        "updated_by": str(plan["updated_by"]),
    }


def _validated_plan_items(
    conn: sqlite3.Connection, items: list[PlanItemInput]
) -> list[tuple[dict[str, object], int, int]]:
    if not items:
        raise ValidationError("feed plan needs at least one item")
    seen: set[str] = set()
    validated: list[tuple[dict[str, object], int, int]] = []
    for ref, qty, meals in items:
        item = _item_row_conn(conn, ref)
        if str(item["ref"]) in seen:
            raise ValidationError("duplicate item in feed plan", detail=str(item["ref"]))
        seen.add(str(item["ref"]))
        validated.append((
            item,
            _qty(qty, "qty_per_day_x100"),
            require_int(meals, "meals_per_day", minimum=1, maximum=MAX_MEALS_PER_DAY),
        ))
    return validated


def create_plan(
    store: Store, *, actor: str, horse_id: int, effective_from: str,
    items: list[PlanItemInput],
) -> dict[str, object]:
    """Create a draft feed plan for a horse (plain integer horse ref)."""
    who, horse = require_actor(actor), _horse_id(horse_id)
    effective, stamp = parse_iso_date(effective_from, "effective_from"), utc_now_iso()
    with store.transaction() as conn:
        validated = _validated_plan_items(conn, items)
        ref = new_reference("FDP")
        cur = conn.execute(
            "INSERT INTO feed_plans (ref, horse_id, effective_from, status,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 'draft', ?, ?, ?, ?)",
            (ref, horse, effective, stamp, who, stamp, who),
        )
        plan_id = int(cur.lastrowid or 0)
        for item, qty, meals in validated:
            conn.execute(
                "INSERT INTO feed_plan_items"
                " (plan_id, item_id, qty_per_day_x100, meals_per_day)"
                " VALUES (?, ?, ?, ?)",
                (plan_id, int(str(item["id"])), qty, meals),
            )
        append_audit(
            conn, actor=who, action="feed.plan.create", entity_type="feed_plan",
            entity_id=ref,
            detail={"horse_id": horse, "effective_from": effective,
                    "items": [str(i[0]["ref"]) for i in validated]},
            at=stamp,
        )
        view = _plan_view_conn(conn, plan_id)
    return view


def get_plan(store: Store, plan_id: int) -> dict[str, object]:
    """One feed plan with its items, by numeric id."""
    checked = require_int(plan_id, "plan_id", minimum=1)
    with store.transaction() as conn:
        return _plan_view_conn(conn, checked)


def activate_plan(store: Store, *, actor: str, plan_id: int) -> dict[str, object]:
    """draft -> active, superseding the horse's previous active plan."""
    who, stamp = require_actor(actor), utc_now_iso()
    checked = require_int(plan_id, "plan_id", minimum=1)
    with store.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM feed_plans WHERE id = ?", (checked,)
        ).fetchone()
        if row is None:
            raise NotFoundError("feed plan not found", detail=str(checked))
        plan = dict(row)
        _check_transition(PLAN_TRANSITIONS, "feed plan",
                          str(plan["status"]), "active")
        previous = conn.execute(
            "SELECT id, ref FROM feed_plans"
            " WHERE horse_id = ? AND status = 'active'",
            (int(str(plan["horse_id"])),),
        ).fetchall()
        for old in previous:
            _check_transition(PLAN_TRANSITIONS, "feed plan", "active", "superseded")
            conn.execute(
                "UPDATE feed_plans SET status = 'superseded', updated_at = ?,"
                " updated_by = ? WHERE id = ?",
                (stamp, who, int(old[0])),
            )
            append_audit(
                conn, actor=who, action="feed.plan.supersede",
                entity_type="feed_plan", entity_id=str(old[1]),
                detail={"superseded_by": str(plan["ref"])}, at=stamp,
            )
        conn.execute(
            "UPDATE feed_plans SET status = 'active', updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (stamp, who, checked),
        )
        append_audit(
            conn, actor=who, action="feed.plan.activate",
            entity_type="feed_plan", entity_id=str(plan["ref"]),
            detail={"horse_id": int(str(plan["horse_id"]))}, at=stamp,
        )
        view = _plan_view_conn(conn, checked)
    return view


def set_plan(
    store: Store, *, actor: str, horse_id: int, effective_from: str,
    items: list[PlanItemInput],
) -> dict[str, object]:
    """Create and immediately activate a plan (the CLI ``plan set``)."""
    draft = create_plan(store, actor=actor, horse_id=horse_id,
                        effective_from=effective_from, items=items)
    return activate_plan(store, actor=actor, plan_id=int(str(draft["id"])))


_PLAN_SORTS = {
    "effective_from": "effective_from",
    "horse_id": "horse_id",
    "status": "status",
    "created_at": "created_at",
}


def list_plans(
    store: Store, *, page: Page, sort: str = "horse_id",
    horse_id: int | None = None, status: str | None = None,
) -> dict[str, object]:
    """Paged plans with items; optional horse/status exact filters."""
    field, descending = require_sort(sort, tuple(_PLAN_SORTS))
    clauses: list[str] = []
    params: list[object] = []
    if horse_id is not None:
        clauses.append("horse_id = ?")
        params.append(_horse_id(horse_id))
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", PLAN_STATUSES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT id FROM feed_plans{where}"
        f" ORDER BY {_PLAN_SORTS[field]} {direction}, id LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    views = [get_plan(store, int(str(r["id"]))) for r in rows]
    return page_of(views, _total(store, f"feed_plans{where}", tuple(params)), page)


def _issue_day_line(
    conn: sqlite3.Connection, *, plan: sqlite3.Row, item_id: int,
    qty_x100: int, day: str, actor: str, stamp: str,
) -> tuple[dict[str, object], bool]:
    """One plan line for a day; returns (entry, was_already_issued)."""
    item = dict(conn.execute(
        "SELECT * FROM stock_items WHERE id = ?", (item_id,)
    ).fetchone())
    entry: dict[str, object] = {
        "plan_id": int(plan[0]), "plan_ref": str(plan[1]),
        "horse_id": int(plan[2]), "item_ref": str(item["ref"]),
        "qty_x100": qty_x100,
    }
    existing = conn.execute(
        "SELECT id FROM stock_movements WHERE kind = 'issue'"
        " AND plan_id = ? AND issue_date = ? AND item_id = ?",
        (int(plan[0]), day, item_id),
    ).fetchone()
    if existing is not None:
        entry["movement_id"] = int(existing[0])
        return entry, True
    view = _insert_movement(
        conn, item=item, kind="issue", qty_x100=-qty_x100,
        unit_cost_cents=int(str(item["avg_cost_cents"])), actor=actor,
        at=stamp, note=f"daily feed {day}", horse_id=int(plan[2]),
        plan_id=int(plan[0]), issue_date=day,
    )
    entry["movement_id"] = view["id"]
    entry["value_cents"] = -int(str(view["value_cents"]))
    return entry, False


def issue_day(store: Store, *, actor: str, date: str) -> dict[str, object]:
    """Issue one day of feed for every active plan effective by ``date``.

    Idempotent per (plan, date, item): a re-run reports lines already
    issued instead of issuing twice or staying silent. One transaction
    for the whole day: insufficient stock anywhere rolls back all.
    """
    who, day, stamp = require_actor(actor), parse_iso_date(date, "date"), utc_now_iso()
    issued: list[dict[str, object]] = []
    already: list[dict[str, object]] = []
    with store.transaction() as conn:
        plans = conn.execute(
            "SELECT id, ref, horse_id FROM feed_plans"
            " WHERE status = 'active' AND effective_from <= ? ORDER BY id",
            (day,),
        ).fetchall()
        for plan in plans:
            lines = conn.execute(
                "SELECT item_id, qty_per_day_x100 FROM feed_plan_items"
                " WHERE plan_id = ? ORDER BY item_id",
                (int(plan[0]),),
            ).fetchall()
            for line in lines:
                entry, was = _issue_day_line(
                    conn, plan=plan, item_id=int(line[0]),
                    qty_x100=int(line[1]), day=day, actor=who, stamp=stamp,
                )
                (already if was else issued).append(entry)
        append_audit(
            conn, actor=who, action="feed.issue_day", entity_type="feed_day",
            entity_id=day,
            detail={"issued": len(issued), "already_issued": len(already)},
            at=stamp,
        )
    return {
        "date": day, "issued": issued, "already_issued": already,
        "issued_count": len(issued), "already_issued_count": len(already),
        "total_value_cents": sum(int(str(e["value_cents"])) for e in issued),
    }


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
    store: Store, *, actor: str, ref: str, counted_qty_x100: int,
    at: str | None = None, note: str | None = None,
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
            (int(str(item["id"])), counted, expected, variance,
             stamp, who, clean_note),
        )
        movement_id: object = None
        if variance != 0:
            view = _insert_movement(
                conn, item=item, kind="adjustment", qty_x100=variance,
                unit_cost_cents=int(str(item["avg_cost_cents"])), actor=who,
                at=stamp, note=clean_note or "stock count variance",
            )
            movement_id = view["id"]
        append_audit(
            conn, actor=who, action="stock.count", entity_type="stock_item",
            entity_id=str(item["ref"]),
            detail={"counted_x100": counted, "expected_x100": expected,
                    "variance_x100": variance},
            at=stamp,
        )
        row = dict(conn.execute(
            "SELECT * FROM stock_counts WHERE id = ?", (cur.lastrowid,)
        ).fetchone())
    result = _count_view(row, str(item["ref"]))
    result["movement_id"] = movement_id
    result["on_hand_x100"] = counted
    return result


def list_counts(
    store: Store, *, ref: str, page: Page, sort: str = "-id"
) -> dict[str, object]:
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
        "items_discontinued": _total(
            store, "stock_items WHERE status = 'discontinued'"),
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
