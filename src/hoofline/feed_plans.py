"""Per-horse feed plans and idempotent daily feed issue."""

from __future__ import annotations

import sqlite3

from hoofline.errors import NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso, where_of
from hoofline.records import check_transition as _check_transition
from hoofline.stock import (
    _horse_id,
    _item_row_conn,
    _qty,
    _total,
)
from hoofline.stock_movements import _insert_movement
from hoofline.store import Store
from hoofline.store import audit_entry as _audit
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
)

PLAN_STATUSES = ("draft", "active", "superseded")
PLAN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active",),
    "active": ("superseded",),
    "superseded": (),
}
MAX_MEALS_PER_DAY = 12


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
        validated.append(
            (
                item,
                _qty(qty, "qty_per_day_x100"),
                require_int(meals, "meals_per_day", minimum=1, maximum=MAX_MEALS_PER_DAY),
            )
        )
    return validated


def create_plan(
    store: Store,
    *,
    actor: str,
    horse_id: int,
    effective_from: str,
    items: list[PlanItemInput],
) -> dict[str, object]:
    """Create a draft feed plan for a horse."""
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
        _audit(
            conn,
            who,
            "feed.plan.create",
            "feed_plan",
            ref,
            {
                "horse_id": horse,
                "effective_from": effective,
                "items": [str(i[0]["ref"]) for i in validated],
            },
            stamp,
        )
        return _plan_view_conn(conn, plan_id)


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
        row = conn.execute("SELECT * FROM feed_plans WHERE id = ?", (checked,)).fetchone()
        if row is None:
            raise NotFoundError("feed plan not found", detail=str(checked))
        plan = dict(row)
        _check_transition(PLAN_TRANSITIONS, "feed plan", str(plan["status"]), "active")
        previous = conn.execute(
            "SELECT id, ref FROM feed_plans WHERE horse_id = ? AND status = 'active'",
            (int(str(plan["horse_id"])),),
        ).fetchall()
        for old in previous:
            _check_transition(PLAN_TRANSITIONS, "feed plan", "active", "superseded")
            conn.execute(
                "UPDATE feed_plans SET status = 'superseded', updated_at = ?,"
                " updated_by = ? WHERE id = ?",
                (stamp, who, int(old[0])),
            )
            _audit(
                conn,
                who,
                "feed.plan.supersede",
                "feed_plan",
                str(old[1]),
                {"superseded_by": str(plan["ref"])},
                stamp,
            )
        conn.execute(
            "UPDATE feed_plans SET status = 'active', updated_at = ?, updated_by = ? WHERE id = ?",
            (stamp, who, checked),
        )
        _audit(
            conn,
            who,
            "feed.plan.activate",
            "feed_plan",
            str(plan["ref"]),
            {"horse_id": int(str(plan["horse_id"]))},
            stamp,
        )
        return _plan_view_conn(conn, checked)


def set_plan(
    store: Store,
    *,
    actor: str,
    horse_id: int,
    effective_from: str,
    items: list[PlanItemInput],
) -> dict[str, object]:
    """Create and immediately activate a plan (the CLI ``plan set``)."""
    draft = create_plan(
        store, actor=actor, horse_id=horse_id, effective_from=effective_from, items=items
    )
    return activate_plan(store, actor=actor, plan_id=int(str(draft["id"])))


_PLAN_SORTS = {
    "effective_from": "effective_from",
    "horse_id": "horse_id",
    "status": "status",
    "created_at": "created_at",
}


def list_plans(
    store: Store,
    *,
    page: Page,
    sort: str = "horse_id",
    horse_id: int | None = None,
    status: str | None = None,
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
    where = where_of(clauses)
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT id FROM feed_plans{where}"
        f" ORDER BY {_PLAN_SORTS[field]} {direction}, id LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    views = [get_plan(store, int(str(r["id"]))) for r in rows]
    return page_of(views, _total(store, f"feed_plans{where}", tuple(params)), page)


def _issue_day_line(
    conn: sqlite3.Connection,
    *,
    plan: sqlite3.Row,
    item_id: int,
    qty_x100: int,
    day: str,
    actor: str,
    stamp: str,
) -> tuple[dict[str, object], bool]:
    """One plan line for a day; returns (entry, was_already_issued)."""
    item = dict(conn.execute("SELECT * FROM stock_items WHERE id = ?", (item_id,)).fetchone())
    entry: dict[str, object] = {
        "plan_id": int(plan[0]),
        "plan_ref": str(plan[1]),
        "horse_id": int(plan[2]),
        "item_ref": str(item["ref"]),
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
        conn,
        item=item,
        kind="issue",
        qty_x100=-qty_x100,
        unit_cost_cents=int(str(item["avg_cost_cents"])),
        actor=actor,
        at=stamp,
        note=f"daily feed {day}",
        horse_id=int(plan[2]),
        plan_id=int(plan[0]),
        issue_date=day,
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
                    conn,
                    plan=plan,
                    item_id=int(line[0]),
                    qty_x100=int(line[1]),
                    day=day,
                    actor=who,
                    stamp=stamp,
                )
                (already if was else issued).append(entry)
        _audit(
            conn,
            who,
            "feed.issue_day",
            "feed_day",
            day,
            {"issued": len(issued), "already_issued": len(already)},
            stamp,
        )
    return {
        "date": day,
        "issued": issued,
        "already_issued": already,
        "issued_count": len(issued),
        "already_issued_count": len(already),
        "total_value_cents": sum(int(str(e["value_cents"])) for e in issued),
    }
