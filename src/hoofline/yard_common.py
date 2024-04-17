"""Shared helpers for the yard domain (boxes, paddocks, turnout).

``horse_id`` is a plain positive integer throughout this domain: the
horses table is built in a parallel branch (migrations 15-19), so no
foreign key can reference it yet. Callers assert horse facts that the
horses domain will later own (for example the isolation flag); see
``docs/yard.md``. Every mutation runs in ``BEGIN IMMEDIATE`` (via
``Store.transaction``) with bound parameters and an audit entry in
the same transaction.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import require_actor, require_int

# Internal table allow-list: names reach SQL only from this mapping,
# never from caller text. Values are the sort allow-list per table.
TABLE_SORTS: dict[str, tuple[str, ...]] = {
    "boxes": ("id", "ref", "barn", "name", "kind", "status", "created_at"),
    "paddocks": ("id", "ref", "name", "capacity_horses", "status", "created_at"),
    "box_assignments": ("id", "box_id", "horse_id", "from_date", "status"),
    "turnout_groups": ("id", "name", "paddock_id", "status", "created_at"),
    "turnout_sessions": ("id", "group_id", "yard_date", "out_at", "status"),
}


def require_id(value: int, field: str) -> int:
    """A stored record id: a true int, at least 1, never clamped."""
    return require_int(value, field, minimum=1)


def require_horse_id(value: int) -> int:
    """Plain-integer horse reference (see module docstring)."""
    return require_int(value, "horse_id", minimum=1)


def meta_values(actor: str) -> tuple[str, str, str, str]:
    """``created_at/by, updated_at/by`` values for one insert."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    return stamp, who, stamp, who


def fetch_one(
    conn: sqlite3.Connection, table: str, record_id: int, label: str
) -> dict[str, object]:
    """Fetch one row by id inside ``conn`` or raise NotFoundError."""
    if table not in TABLE_SORTS:
        raise ConflictError("unknown yard table", detail=table)
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"{label} not found", detail=str(record_id))
    return dict(row)


def fetch_by_ref(store: Store, table: str, ref: str, label: str) -> dict[str, object]:
    """Fetch one row by its human reference or raise NotFoundError."""
    if table not in TABLE_SORTS:
        raise ConflictError("unknown yard table", detail=table)
    row = store.query_one(f"SELECT * FROM {table} WHERE ref = ?", (ref,))
    if row is None:
        raise NotFoundError(f"{label} not found", detail=ref)
    return row


def require_transition(
    label: str, current: str, target: str, allowed: dict[str, tuple[str, ...]]
) -> None:
    """Raise ConflictError naming from/to for unlisted transitions."""
    if target not in allowed.get(current, ()):
        raise ConflictError(
            f"{label} cannot move from {current} to {target}",
            detail=f"{current} -> {target}",
        )


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: int,
    detail: dict[str, object],
) -> None:
    """Append the audit entry for one yard mutation."""
    append_audit(
        conn,
        actor=require_actor(actor),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        detail=detail,
    )


def list_page(
    store: Store,
    table: str,
    *,
    page: Page,
    sort: str,
    where: str = "",
    params: tuple[object, ...] = (),
    columns: str = "*",
    column_params: tuple[object, ...] = (),
) -> dict[str, object]:
    """One bounded page; sort maps through the table allow-list only.

    ``where``/``columns`` are internal constants from service code,
    never caller text; every value still travels as a bound parameter.
    """
    allowed = TABLE_SORTS.get(table)
    if allowed is None:
        raise ConflictError("unknown yard table", detail=table)
    field, descending = require_sort(sort, allowed)
    direction = "DESC" if descending else "ASC"
    clause = f" WHERE {where}" if where else ""
    total_row = store.query_one(f"SELECT COUNT(*) AS n FROM {table}{clause}", params)
    total = int(str(total_row["n"])) if total_row else 0
    rows = store.query(
        f"SELECT {columns} FROM {table}{clause}"
        f" ORDER BY {field} {direction}, id ASC LIMIT ? OFFSET ?",
        (*column_params, *params, page.limit, page.offset),
    )
    return page_of(rows, total, page)


def touch(conn: sqlite3.Connection, table: str, record_id: int, actor: str) -> None:
    """Stamp ``updated_at/by`` on one row inside ``conn``."""
    if table not in TABLE_SORTS:
        raise ConflictError("unknown yard table", detail=table)
    conn.execute(
        f"UPDATE {table} SET updated_at = ?, updated_by = ? WHERE id = ?",
        (utc_now_iso(), require_actor(actor), record_id),
    )


def get_by_id(store: Store, table: str, record_id: int, label: str) -> dict[str, object]:
    """Read one row by id outside a transaction."""
    if table not in TABLE_SORTS:
        raise ConflictError("unknown yard table", detail=table)
    row = store.query_one(f"SELECT * FROM {table} WHERE id = ?", (record_id,))
    if row is None:
        raise NotFoundError(f"{label} not found", detail=str(record_id))
    return row


def insert_row(
    conn: sqlite3.Connection, table: str, values: dict[str, object], actor: str
) -> int:
    """Insert one row plus meta columns; returns the new id.

    Column names are internal constants from service code; every
    value is a bound parameter. Uniqueness stays the caller's check
    so conflicts can name the business rule, not the constraint.
    """
    if table not in TABLE_SORTS:
        raise ConflictError("unknown yard table", detail=table)
    columns = [*values, "created_at", "created_by", "updated_at", "updated_by"]
    marks = ", ".join("?" for _ in columns)
    cursor = conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})",
        (*values.values(), *meta_values(actor)),
    )
    return int(cursor.lastrowid or 0)


def yard_today() -> str:
    """Today as a yard-local date; UTC until yard timezones land."""
    return datetime.now(timezone.utc).date().isoformat()
