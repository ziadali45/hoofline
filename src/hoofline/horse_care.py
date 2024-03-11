"""Horse measurements, flags, and notes (migrations 18-19).

Weight is integer kg x10, never a float; condition is the 1-9 scale.
Flags are soft state: clearing stamps who/when, never deletes.
"""

from __future__ import annotations

from datetime import date

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horses import audit_horse, date_not_future, ensure_not_deceased, fetch_horse
from hoofline.horses import resolve_today
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int, require_text

FLAG_KINDS = ("isolation", "medical", "behaviour", "feeding", "other")
MEASURE_SORTABLE = ("measured_on", "weight_kg_x10", "condition_score")


def present_measurement(row: dict[str, object]) -> dict[str, object]:
    """Add the exact ``weight_kg`` text form of the stored x10 integer."""
    x10 = int(str(row["weight_kg_x10"]))
    return {**row, "weight_kg": f"{x10 // 10}.{x10 % 10}"}


def add_measurement(
    store: Store, ref: str, *, actor: str, measured_on: str,
    weight_kg_x10: int, condition_score: int, today: date | None = None,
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
        audit_horse(conn, who, "horse.measure.add", horse,
                    {"measured_on": measured, "weight_kg_x10": weight, "score": score}, stamp)
        row = conn.execute("SELECT * FROM horse_measurements WHERE id = ?",
                           (cursor.lastrowid,)).fetchone()
    return present_measurement(dict(row))


def scoped_page(
    store: Store, ref: str, table: str, *, page: Page, sort: str,
    allowed: tuple[str, ...], extra: str = "", params: tuple[object, ...] = (),
) -> dict[str, object]:
    """One page of a horse-scoped table; table/sort are internal allow-lists."""
    if table not in ("horse_measurements", "horse_flags", "horse_notes"):
        raise ValidationError("unknown horse-scoped table", detail=table)
    field, descending = require_sort(sort, allowed)
    horse = fetch_horse(store.conn, ref)
    where = f"horse_id = ?{extra}"
    total = store.query_one(f"SELECT COUNT(*) AS n FROM {table} WHERE {where}",
                            (horse["id"], *params))
    rows = store.query(
        f"SELECT * FROM {table} WHERE {where} ORDER BY {field}"
        f" {'DESC' if descending else 'ASC'}, id DESC LIMIT ? OFFSET ?",
        (horse["id"], *params, page.limit, page.offset),
    )
    return page_of(rows, int(str(total["n"])) if total else 0, page)


def list_measurements(
    store: Store, ref: str, *, page: Page, sort: str = "-measured_on",
) -> dict[str, object]:
    """Measurement history, newest first unless another sort is named."""
    result = scoped_page(store, ref, "horse_measurements", page=page, sort=sort,
                         allowed=MEASURE_SORTABLE)
    items = result["items"]
    assert isinstance(items, list)
    result["items"] = [present_measurement(row) for row in items]
    return result


def add_flag(
    store: Store, ref: str, *, actor: str, kind: str, detail: str,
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
            raise ConflictError("identical active flag already exists",
                                detail=f"flag {dupe[0]}")
        cursor = conn.execute(
            "INSERT INTO horse_flags (horse_id, kind, detail, is_active,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
            (horse["id"], flag_kind, text, stamp, who, stamp, who),
        )
        audit_horse(conn, who, "horse.flag.add", horse,
                    {"flag_id": cursor.lastrowid, "kind": flag_kind}, stamp)
        row = conn.execute("SELECT * FROM horse_flags WHERE id = ?",
                           (cursor.lastrowid,)).fetchone()
    return dict(row)


def list_flags(
    store: Store, ref: str, *, page: Page, active_only: bool,
    sort: str = "-created_at",
) -> dict[str, object]:
    """Flags for one horse, optionally only those still active."""
    extra = " AND is_active = 1" if active_only else ""
    return scoped_page(store, ref, "horse_flags", page=page, sort=sort,
                       allowed=("created_at", "kind", "id"), extra=extra)
