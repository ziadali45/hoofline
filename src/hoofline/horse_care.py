"""Horse measurements, flags, and notes (migrations 18-19).

Weight is integer kg x10, never a float; condition is the 1-9 scale.
Flags are soft state: clearing stamps who/when, never deletes.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horses import (
    audit_horse,
    date_not_future,
    ensure_not_deceased,
    fetch_horse,
    resolve_today,
)
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int, require_text

FLAG_KINDS = ("isolation", "medical", "behaviour", "feeding", "other")
MEASURE_SORTABLE = ("measured_on", "weight_kg_x10", "condition_score")


def _row_by_id(conn: sqlite3.Connection, table: str, row_id: object) -> dict[str, object]:
    """Fetch one just-written row from an allow-listed care table."""
    if table not in ("horse_measurements", "horse_flags", "horse_notes"):
        raise ValidationError("unknown horse-scoped table", detail=table)
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    return dict(row)


def present_measurement(row: dict[str, object]) -> dict[str, object]:
    """Add the exact ``weight_kg`` text form of the stored x10 integer."""
    x10 = int(str(row["weight_kg_x10"]))
    return {**row, "weight_kg": f"{x10 // 10}.{x10 % 10}"}


def add_measurement(
    store: Store,
    ref: str,
    *,
    actor: str,
    measured_on: str,
    weight_kg_x10: int,
    condition_score: int,
    today: date | None = None,
) -> dict[str, object]:
    """Record one weighing; dates before birth or in future are rejected."""
    who = require_actor(actor)
    measured = date_not_future(measured_on, "measured_on", resolve_today(today))
    weight = require_int(weight_kg_x10, "weight_kg_x10", minimum=500, maximum=20000)
    score = require_int(condition_score, "condition_score", minimum=1, maximum=9)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, ref)
        ensure_not_deceased(horse, "be measured")
        if measured < str(horse["birth_date"]):
            raise ValidationError("measured_on is before birth_date", detail=measured)
        cursor = conn.execute(
            "INSERT INTO horse_measurements (horse_id, measured_on, weight_kg_x10,"
            " condition_score, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (horse["id"], measured, weight, score, stamp, who, stamp, who),
        )
        audit_horse(
            conn,
            who,
            "horse.measure.add",
            horse,
            {"measured_on": measured, "weight_kg_x10": weight, "score": score},
            stamp,
        )
        row = _row_by_id(conn, "horse_measurements", cursor.lastrowid)
    return present_measurement(row)


def scoped_page(
    store: Store,
    ref: str,
    table: str,
    *,
    page: Page,
    sort: str,
    allowed: tuple[str, ...],
    extra: str = "",
    params: tuple[object, ...] = (),
) -> dict[str, object]:
    """One page of a horse-scoped table; table/sort are internal allow-lists."""
    if table not in ("horse_measurements", "horse_flags", "horse_notes"):
        raise ValidationError("unknown horse-scoped table", detail=table)
    field, descending = require_sort(sort, allowed)
    horse = fetch_horse(store.conn, ref)
    where = f"horse_id = ?{extra}"
    total = store.query_one(
        f"SELECT COUNT(*) AS n FROM {table} WHERE {where}", (horse["id"], *params)
    )
    rows = store.query(
        f"SELECT * FROM {table} WHERE {where} ORDER BY {field}"
        f" {'DESC' if descending else 'ASC'}, id DESC LIMIT ? OFFSET ?",
        (horse["id"], *params, page.limit, page.offset),
    )
    return page_of(rows, int(str(total["n"])) if total else 0, page)


def list_measurements(
    store: Store,
    ref: str,
    *,
    page: Page,
    sort: str = "-measured_on",
) -> dict[str, object]:
    """Measurement history, newest first unless another sort is named."""
    result = scoped_page(
        store, ref, "horse_measurements", page=page, sort=sort, allowed=MEASURE_SORTABLE
    )
    items = result["items"]
    if not isinstance(items, list):
        raise TypeError("items must be a list")
    result["items"] = [present_measurement(row) for row in items]
    return result


def add_flag(
    store: Store,
    ref: str,
    *,
    actor: str,
    kind: str,
    detail: str,
) -> dict[str, object]:
    """Raise an active flag; an identical active flag is a conflict."""
    who = require_actor(actor)
    flag_kind = require_choice(kind, "kind", FLAG_KINDS)
    text = require_text(detail, "detail")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, ref)
        ensure_not_deceased(horse, "be flagged")
        dupe = conn.execute(
            "SELECT id FROM horse_flags WHERE horse_id = ? AND kind = ?"
            " AND detail = ? AND is_active = 1",
            (horse["id"], flag_kind, text),
        ).fetchone()
        if dupe is not None:
            raise ConflictError("identical active flag already exists", detail=f"flag {dupe[0]}")
        cursor = conn.execute(
            "INSERT INTO horse_flags (horse_id, kind, detail, is_active,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
            (horse["id"], flag_kind, text, stamp, who, stamp, who),
        )
        audit_horse(
            conn,
            who,
            "horse.flag.add",
            horse,
            {"flag_id": cursor.lastrowid, "kind": flag_kind},
            stamp,
        )
        return _row_by_id(conn, "horse_flags", cursor.lastrowid)


def list_flags(
    store: Store,
    ref: str,
    *,
    page: Page,
    active_only: bool,
    sort: str = "-created_at",
) -> dict[str, object]:
    """Flags for one horse, optionally only those still active."""
    extra = " AND is_active = 1" if active_only else ""
    return scoped_page(
        store,
        ref,
        "horse_flags",
        page=page,
        sort=sort,
        allowed=("created_at", "kind", "id"),
        extra=extra,
    )


def clear_flag(
    store: Store,
    ref: str,
    *,
    actor: str,
    flag_id: int,
) -> dict[str, object]:
    """Clear one active flag, stamping who and when; history stays."""
    who = require_actor(actor)
    fid = require_int(flag_id, "flag_id", minimum=1)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, ref)
        row = conn.execute(
            "SELECT * FROM horse_flags WHERE id = ? AND horse_id = ?", (fid, horse["id"])
        ).fetchone()
        if row is None:
            raise NotFoundError("flag not found for horse", detail=f"{ref} flag {fid}")
        if not row["is_active"]:
            raise ConflictError("flag is already cleared", detail=f"flag {fid}")
        conn.execute(
            "UPDATE horse_flags SET is_active = 0, cleared_at = ?, cleared_by = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (stamp, who, stamp, who, fid),
        )
        audit_horse(conn, who, "horse.flag.clear", horse, {"flag_id": fid}, stamp)
        return _row_by_id(conn, "horse_flags", fid)


def add_note(
    store: Store,
    ref: str,
    *,
    actor: str,
    body: str,
    pinned: bool,
) -> dict[str, object]:
    """Append a note; notes remain allowed after retirement or death."""
    who = require_actor(actor)
    text = require_text(body, "body", max_length=2000)
    if not isinstance(pinned, bool):
        raise ValidationError("pinned must be true or false", detail=repr(pinned))
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, ref)
        cursor = conn.execute(
            "INSERT INTO horse_notes (horse_id, body, pinned, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (horse["id"], text, int(pinned), stamp, who, stamp, who),
        )
        audit_horse(
            conn,
            who,
            "horse.note.add",
            horse,
            {"note_id": cursor.lastrowid, "pinned": pinned},
            stamp,
        )
        return _row_by_id(conn, "horse_notes", cursor.lastrowid)


def list_notes(
    store: Store,
    ref: str,
    *,
    page: Page,
    sort: str = "-pinned",
) -> dict[str, object]:
    """Notes for one horse, pinned first unless another sort is named."""
    return scoped_page(
        store, ref, "horse_notes", page=page, sort=sort, allowed=("pinned", "created_at", "id")
    )
