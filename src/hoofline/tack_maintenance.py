"""Tack maintenance and safety checks (migrations 72-73).

Maintenance kinds are ``clean``, ``repair``, and ``fit_check``.
A fit check is saddle-only and schedules the next one 180 days
out (stored ``next_due_on``, never recomputed on read). A repair
recorded on a repair-status item completes the repair: condition
becomes ``worn`` and the item returns to ``stored``. Checks are
pass/fail inspections; a fail parks the item in repair and ends
any active assignment on the check date. See ``docs/tack.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.records import Page, page_of, paged, stamp, total, utc_now_iso, where_of
from hoofline.store import Store
from hoofline.tack_assignments import active_assignment, close_assignment
from hoofline.tack_common import (
    CHECK_RESULTS,
    MAINTENANCE_KINDS,
    audit,
    fetch_ref,
    fit_due_on,
    item_label,
    meta,
)
from hoofline.validation import optional_text, parse_iso_date, require_actor
from hoofline.validation import require_choice as require_choice
from hoofline.validation import require_money_cents as require_money_cents
from hoofline.validation import require_text as require_text


def maintenance_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    item_ref, item_name = item_label(conn, row["item_id"])
    return {
        "id": int(str(row["id"])),
        "item_ref": item_ref,
        "item_name": item_name,
        "kind": str(row["kind"]),
        "at": str(row["at"]),
        "cost_cents": int(str(row["cost_cents"])),
        "next_due_on": row["next_due_on"],
        "note": row["note"],
        **meta(row),
    }


def record_maintenance(
    store: Store,
    *,
    actor: str,
    ref: str,
    kind: str,
    on: str,
    cost_cents: int,
    note: str | None = None,
) -> dict[str, object]:
    """Record clean/repair/fit_check work on an item, dated ``on``."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", MAINTENANCE_KINDS)
    day = parse_iso_date(on, "on")
    cost = require_money_cents(cost_cents, "cost_cents")
    clean_note = optional_text(note, "note", max_length=500)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        item = fetch_ref(conn, "tack item", ref)
        if item["status"] in ("retired", "lost"):
            raise ConflictError(f"{item['status']} item takes no maintenance", detail=ref)
        if clean_kind == "fit_check" and item["kind"] != "saddle":
            raise ConflictError("fit checks are for saddles only", detail=ref)
        next_due = fit_due_on(day) if clean_kind == "fit_check" else None
        cursor = conn.execute(
            "INSERT INTO tack_maintenance (item_id, at, kind, cost_cents, next_due_on,"
            " note, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (item["id"], day, clean_kind, cost, next_due, clean_note, stamp, who, stamp, who),
        )
        if clean_kind == "repair" and item["status"] == "repair":
            conn.execute(
                "UPDATE tack_items SET status = 'stored', condition = 'worn',"
                " updated_at = ?, updated_by = ? WHERE id = ?",
                (stamp, who, item["id"]),
            )
        audit(
            conn,
            who,
            f"tack.maintain.{clean_kind}",
            ref,
            {"on": day, "cost_cents": cost, "next_due_on": next_due},
            stamp,
        )
        row = conn.execute(
            "SELECT * FROM tack_maintenance WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return maintenance_view(conn, dict(row))


_SORTS = {
    "at": "m.at",
    "kind": "m.kind",
    "cost_cents": "m.cost_cents",
    "next_due_on": "m.next_due_on",
    "item": "t.ref",
    "id": "m.id",
}


def list_maintenance(
    store: Store,
    *,
    page: Page,
    sort: str = "-at",
    item_ref: str | None = None,
    kind: str | None = None,
) -> dict[str, object]:
    """Paged maintenance history; filter by item and/or kind."""
    clauses: list[str] = []
    params: list[object] = []
    if item_ref is not None:
        clauses.append("t.ref = ?")
        params.append(require_text(item_ref, "item ref", max_length=20))
    if kind is not None:
        clauses.append("m.kind = ?")
        params.append(require_choice(kind, "kind", MAINTENANCE_KINDS))
    from_where = f"tack_maintenance m JOIN tack_items t ON t.id = m.item_id{where_of(clauses)}"
    rows = paged(
        store,
        select="SELECT m.*",
        from_where=from_where,
        params=tuple(params),
        order="m.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, from_where, tuple(params))
    with store.transaction() as conn:
        items = [maintenance_view(conn, row) for row in rows]
    return page_of(items, count, page)


def next_fit_due(conn: sqlite3.Connection, item: dict[str, object]) -> str | None:
    """Saddle fit due date: last fit check +180d, else purchase +180d."""
    if item["kind"] != "saddle":
        return None
    row = conn.execute(
        "SELECT next_due_on FROM tack_maintenance WHERE item_id = ?"
        " AND kind = 'fit_check' ORDER BY at DESC, id DESC LIMIT 1",
        (item["id"],),
    ).fetchone()
    return str(row[0]) if row else fit_due_on(str(item["purchased_on"]))


def check_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    item_ref, item_name = item_label(conn, row["item_id"])
    return {
        "id": int(str(row["id"])),
        "item_ref": item_ref,
        "item_name": item_name,
        "at": str(row["at"]),
        "actor": str(row["actor"]),
        "result": str(row["result"]),
        "notes": row["notes"],
        **meta(row),
    }


def record_check(
    store: Store,
    *,
    actor: str,
    ref: str,
    result: str,
    at: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Record a pass/fail safety check; fail parks the item in repair.

    A failed check ends any active assignment on the check date so
    the horse is never left with unsafe tack, and moves condition
    and status to ``repair`` together. A pass changes no state.
    """
    who = require_actor(actor)
    clean_result = require_choice(result, "result", CHECK_RESULTS)
    moment = stamp(at)
    clean_notes = optional_text(notes, "notes", max_length=500)
    with store.transaction() as conn:
        item = fetch_ref(conn, "tack item", ref)
        if item["status"] in ("retired", "lost"):
            raise ConflictError(f"{item['status']} item takes no checks", detail=ref)
        cursor = conn.execute(
            "INSERT INTO tack_checks (item_id, at, actor, result, notes, created_at,"
            " created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (item["id"], moment, who, clean_result, clean_notes, moment, who, moment, who),
        )
        if clean_result == "fail":
            assignment = active_assignment(conn, item["id"])
            if assignment is not None:
                close_assignment(conn, assignment, to_date=moment[:10], actor=who, stamp=moment)
            conn.execute(
                "UPDATE tack_items SET status = 'repair', condition = 'repair',"
                " updated_at = ?, updated_by = ? WHERE id = ?",
                (moment, who, item["id"]),
            )
        audit(
            conn,
            who,
            f"tack.check.{clean_result}",
            ref,
            {"at": moment, "notes": clean_notes},
            moment,
        )
        row = conn.execute("SELECT * FROM tack_checks WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return check_view(conn, dict(row))


_CHECK_SORTS = {"at": "c.at", "result": "c.result", "item": "t.ref", "id": "c.id"}


def list_checks(
    store: Store,
    *,
    page: Page,
    sort: str = "-at",
    item_ref: str | None = None,
    result: str | None = None,
) -> dict[str, object]:
    """Paged check history; filter by item and/or pass/fail result."""
    clauses: list[str] = []
    params: list[object] = []
    if item_ref is not None:
        clauses.append("t.ref = ?")
        params.append(require_text(item_ref, "item ref", max_length=20))
    if result is not None:
        clauses.append("c.result = ?")
        params.append(require_choice(result, "result", CHECK_RESULTS))
    from_where = f"tack_checks c JOIN tack_items t ON t.id = c.item_id{where_of(clauses)}"
    rows = paged(
        store,
        select="SELECT c.*",
        from_where=from_where,
        params=tuple(params),
        order="c.id",
        page=page,
        sort=sort,
        sorts=_CHECK_SORTS,
    )
    count = total(store, from_where, tuple(params))
    with store.transaction() as conn:
        items = [check_view(conn, row) for row in rows]
    return page_of(items, count, page)


def last_check(conn: sqlite3.Connection, item_id: object) -> dict[str, object] | None:
    """Most recent check row for an item, or None if never checked."""
    row = conn.execute(
        "SELECT * FROM tack_checks WHERE item_id = ? ORDER BY at DESC, id DESC LIMIT 1", (item_id,)
    ).fetchone()
    return dict(row) if row is not None else None
