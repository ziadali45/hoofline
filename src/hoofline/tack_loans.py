"""Tack loans: borrow an item out, return it, overdue tracking.

One active loan per item (partial unique index). Only ``stored``
items can be loaned: assigned, repair, retired, or lost items are
refused, as is a second loan while one is out. ``due_on`` is a
yard date on/after the out date; a loan is overdue when
``due_on < today`` and it has not been returned. Returning stamps
``returned_at`` and never edits the loan terms. See docs/tack.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, page_of, paged, stamp, total, where_of
from hoofline.store import Store
from hoofline.tack_common import active_loan, audit, fetch_ref, meta
from hoofline.validation import parse_iso_date, require_actor, require_text


def loan_view(conn: sqlite3.Connection, row: dict[str, object], *,
              today: str | None = None) -> dict[str, object]:
    item = conn.execute("SELECT ref, name, kind FROM tack_items WHERE id = ?",
                        (row["item_id"],)).fetchone()
    overdue = bool(today and row["returned_at"] is None and str(row["due_on"]) < today)
    return {
        "id": int(str(row["id"])), "item_ref": str(item[0]) if item else None,
        "item_name": str(item[1]) if item else None,
        "borrower": str(row["borrower"]), "out_at": str(row["out_at"]),
        "due_on": str(row["due_on"]), "returned_at": row["returned_at"],
        "active": row["returned_at"] is None, "overdue": overdue, **meta(row),
    }


def loan_item(store: Store, *, actor: str, ref: str, borrower: str, due_on: str,
              out_at: str | None = None) -> dict[str, object]:
    """Loan a stored item to a named borrower until ``due_on``."""
    who = require_actor(actor)
    clean_borrower = require_text(borrower, "borrower", max_length=120)
    due = parse_iso_date(due_on, "due_on")
    moment = stamp(out_at)
    if due < moment[:10]:
        raise ValidationError("due_on must not precede the loan date", detail=due)
    with store.transaction() as conn:
        item = fetch_ref(conn, "tack item", ref)
        if item["status"] != "stored":
            raise ConflictError(f"{item['status']} item cannot be loaned", detail=ref)
        active = conn.execute(
            "SELECT borrower FROM tack_loans WHERE item_id = ? AND returned_at IS NULL",
            (item["id"],)).fetchone()
        if active is not None:
            raise ConflictError("item is already on loan", detail=str(active[0]))
        cursor = conn.execute(
            "INSERT INTO tack_loans (item_id, borrower, out_at, due_on, created_at,"
            " created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (item["id"], clean_borrower, moment, due, moment, who, moment, who))
        audit(conn, who, "tack.loan", ref,
              {"borrower": clean_borrower, "due_on": due}, moment)
        row = conn.execute("SELECT * FROM tack_loans WHERE id = ?",
                           (cursor.lastrowid,)).fetchone()
        return loan_view(conn, dict(row), today=moment[:10])


def return_loan(store: Store, *, actor: str, ref: str,
                returned_at: str | None = None) -> dict[str, object]:
    """Return the item's active loan; late returns stay on record.

    The returned view carries ``overdue`` as it stood on the return
    date (due before that date), so a late return is visible in
    the result and the audit detail, never silently forgiven.
    """
    who = require_actor(actor)
    moment = stamp(returned_at)
    with store.transaction() as conn:
        item = fetch_ref(conn, "tack item", ref)
        loan = active_loan(conn, item["id"])
        if loan is None:
            raise ConflictError("item has no active loan", detail=ref)
        if moment < str(loan["out_at"]):
            raise ValidationError("returned_at precedes out_at", detail=moment)
        conn.execute(
            "UPDATE tack_loans SET returned_at = ?, updated_at = ?, updated_by = ?"
            " WHERE id = ?", (moment, moment, who, loan["id"]))
        late = str(loan["due_on"]) < moment[:10]
        audit(conn, who, "tack.return", ref,
              {"borrower": loan["borrower"], "due_on": loan["due_on"], "late": late}, moment)
        row = conn.execute("SELECT * FROM tack_loans WHERE id = ?", (loan["id"],)).fetchone()
        view = loan_view(conn, dict(row), today=moment[:10])
        view["overdue"] = late
        return view


_SORTS = {"out_at": "l.out_at", "due_on": "l.due_on", "borrower": "l.borrower",
          "item": "t.ref", "id": "l.id"}


def list_loans(store: Store, *, page: Page, sort: str = "-out_at", today: str,
               item_ref: str | None = None, borrower: str | None = None,
               active: bool | None = None,
               overdue_only: bool = False) -> dict[str, object]:
    """Paged loans; ``today`` (explicit) drives the overdue flag/filter."""
    day = parse_iso_date(today, "today")
    clauses: list[str] = []
    params: list[object] = []
    if item_ref is not None:
        clauses.append("t.ref = ?")
        params.append(require_text(item_ref, "item ref", max_length=20))
    if borrower is not None:
        clauses.append("l.borrower = ?")
        params.append(require_text(borrower, "borrower", max_length=120))
    if active is not None:
        clauses.append("l.returned_at IS NULL" if active else "l.returned_at IS NOT NULL")
    if overdue_only:
        clauses.append("l.returned_at IS NULL AND l.due_on < ?")
        params.append(day)
    from_where = f"tack_loans l JOIN tack_items t ON t.id = l.item_id{where_of(clauses)}"
    rows = paged(store, select="SELECT l.*", from_where=from_where, params=tuple(params),
                 order="l.id", page=page, sort=sort, sorts=_SORTS)
    count = total(store, from_where, tuple(params))
    with store.transaction() as conn:
        items = [loan_view(conn, row, today=day) for row in rows]
    return page_of(items, count, page)
