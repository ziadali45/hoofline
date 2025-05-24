"""Tack assignments: one active assignment per item, dated history.

Assigning moves ``stored -> in_use``; unassigning closes the row
with ``to_date``. Owner tack only fits that owner's horses; repair,
retired, lost, or loaned items cannot be assigned. See docs/tack.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.lesson_common import paged, total
from hoofline.records import Page, page_of, utc_now_iso, where_of
from hoofline.store import Store
from hoofline.tack_common import audit, fetch_ref, item_view, meta
from hoofline.tack_items import active_loan_id
from hoofline.validation import parse_iso_date, require_actor, require_text


def assignment_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    item = conn.execute("SELECT ref, name, kind FROM tack_items WHERE id = ?",
                        (row["item_id"],)).fetchone()
    horse = conn.execute("SELECT ref, name FROM horses WHERE id = ?",
                         (row["horse_id"],)).fetchone()
    return {
        "id": int(str(row["id"])), "item_ref": str(item[0]) if item else None,
        "item_name": str(item[1]) if item else None,
        "kind": str(item[2]) if item else None,
        "horse_ref": str(horse[0]) if horse else None,
        "horse_name": str(horse[1]) if horse else None,
        "from_date": str(row["from_date"]), "to_date": row["to_date"],
        "active": row["to_date"] is None, **meta(row),
    }


def assign_item(store: Store, *, actor: str, ref: str, horse_ref: str,
                from_date: str) -> dict[str, object]:
    """Assign a stored item to a horse from a yard date."""
    who = require_actor(actor)
    start = parse_iso_date(from_date, "from_date")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        item = fetch_ref(conn, "tack item", ref)
        horse = fetch_ref(conn, "horse", horse_ref)
        if item["status"] != "stored":
            raise ConflictError(f"{item['status']} item cannot be assigned", detail=ref)
        if active_loan_id(conn, item["id"]) is not None:
            raise ConflictError("item is out on loan", detail=ref)
        if horse["status"] in ("retired", "deceased", "expected"):
            raise ConflictError(f"{horse['status']} horse cannot take tack", detail=horse_ref)
        if item["owner_id"] is not None:
            owns = conn.execute(
                "SELECT 1 FROM horse_owners WHERE horse_id = ? AND owner_id = ?",
                (horse["id"], item["owner_id"])).fetchone()
            if owns is None:
                raise ConflictError("owner tack only fits that owner's horses", detail=ref)
        conn.execute(
            "INSERT INTO tack_assignments (item_id, horse_id, from_date, created_at,"
            " created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (item["id"], horse["id"], start, stamp, who, stamp, who))
        conn.execute(
            "UPDATE tack_items SET status = 'in_use', updated_at = ?, updated_by = ?"
            " WHERE id = ?", (stamp, who, item["id"]))
        audit(conn, who, "tack.assign", ref,
              {"horse_ref": horse_ref, "from_date": start}, stamp)
        return item_view(conn, fetch_ref(conn, "tack item", ref))


def active_assignment(conn: sqlite3.Connection, item_id: object) -> dict[str, object] | None:
    row = conn.execute(
        "SELECT * FROM tack_assignments WHERE item_id = ? AND to_date IS NULL",
        (item_id,)).fetchone()
    return dict(row) if row is not None else None


def close_assignment(conn: sqlite3.Connection, assignment: dict[str, object],
                     *, to_date: str, actor: str, stamp: str) -> None:
    """Close one assignment row; the caller moves the item status."""
    conn.execute(
        "UPDATE tack_assignments SET to_date = ?, updated_at = ?, updated_by = ?"
        " WHERE id = ?", (to_date, stamp, actor, assignment["id"]))


def unassign_item(store: Store, *, actor: str, ref: str, to_date: str) -> dict[str, object]:
    """Return an in-use item to storage, closing its assignment.

    ``to_date`` may equal ``from_date`` (same-day return) but never
    precede it; the closed row stays as dated history.
    """
    who = require_actor(actor)
    end = parse_iso_date(to_date, "to_date")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        item = fetch_ref(conn, "tack item", ref)
        assignment = active_assignment(conn, item["id"])
        if assignment is None:
            raise ConflictError("item has no active assignment", detail=ref)
        if end < str(assignment["from_date"]):
            raise ConflictError("to_date precedes from_date", detail=str(assignment["from_date"]))
        close_assignment(conn, assignment, to_date=end, actor=who, stamp=stamp)
        conn.execute(
            "UPDATE tack_items SET status = 'stored', updated_at = ?, updated_by = ?"
            " WHERE id = ?", (stamp, who, item["id"]))
        audit(conn, who, "tack.unassign", ref, {"to_date": end}, stamp)
        return item_view(conn, fetch_ref(conn, "tack item", ref))


_SORTS = {"from_date": "a.from_date", "to_date": "a.to_date", "item": "t.ref",
          "horse": "h.ref", "id": "a.id"}


def list_assignments(store: Store, *, page: Page, sort: str = "-from_date",
                     item_ref: str | None = None, horse_ref: str | None = None,
                     active: bool | None = None) -> dict[str, object]:
    """Paged assignment history; filter by item, horse, active flag."""
    clauses: list[str] = []
    params: list[object] = []
    for column, value, field in (("t.ref", item_ref, "item ref"),
                                 ("h.ref", horse_ref, "horse ref")):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(require_text(value, field, max_length=20))
    if active is not None:
        clauses.append("a.to_date IS NULL" if active else "a.to_date IS NOT NULL")
    from_where = ("tack_assignments a JOIN tack_items t ON t.id = a.item_id"
                  f" JOIN horses h ON h.id = a.horse_id{where_of(clauses)}")
    rows = paged(store, select="SELECT a.*", from_where=from_where, params=tuple(params),
                 order="a.id", page=page, sort=sort, sorts=_SORTS)
    count = total(store, from_where, tuple(params))
    with store.transaction() as conn:
        items = [assignment_view(conn, row) for row in rows]
    return page_of(items, count, page)


def current_assignment(store: Store, ref: str) -> dict[str, object] | None:
    """The item's active assignment view, or None when stored/loaned."""
    with store.transaction() as conn:
        item = fetch_ref(conn, "tack item", ref)
        assignment = active_assignment(conn, item["id"])
        return assignment_view(conn, assignment) if assignment else None
