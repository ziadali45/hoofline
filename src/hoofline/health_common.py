"""Shared helpers for visits and health records (migrations 40-44).

Money is integer USD cents, dates are yard-local ``YYYY-MM-DD``,
timestamps are UTC ISO with ``Z``. Nothing here clamps, defaults, or
skips: invalid input raises a typed error naming the field, state
transitions outside the explicit tables raise :class:`ConflictError`
naming from/to, and every mutation runs in a ``BEGIN IMMEDIATE``
transaction with its audit entry in the same commit. ``horse_id``
and ``bill_owner_id`` are plain positive integers (no foreign key
yet; see ``docs/visits-health.md``).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, timedelta

from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import (
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_int,
    require_text,
)

PRO_KINDS = ("farrier", "vet", "dentist", "physio")
PRO_STATUSES = ("active", "archived")
VISIT_KINDS = ("routine", "emergency", "followup")
VISIT_STATUSES = ("scheduled", "confirmed", "completed", "cancelled", "no_show")
EVENT_KINDS = ("illness", "injury", "treatment", "observation")
PROGRAMME_STATUSES = ("active", "archived")
MAX_INTERVAL_DAYS = 3650
MAX_WINDOW_DAYS = 365
MAX_DURATION_MIN = 1440

# Explicit state machine: any pair not listed is a ConflictError.
VISIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("confirmed", "cancelled", "no_show"),
    "confirmed": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
PRO_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("archived",),
    "archived": (),
}


def horse_id(value: int) -> int:
    """Plain positive horse reference; no FK exists yet (see docs)."""
    return require_int(value, "horse_id", minimum=1)


def stamp(at: str | None) -> str:
    """Explicit timestamp normalized to UTC, else the current time."""
    return parse_iso_datetime(at, "at") if at is not None else utc_now_iso()


def yard_date(value: str, field: str) -> date:
    """Parse a yard-local ``YYYY-MM-DD`` date, loudly."""
    return date.fromisoformat(parse_iso_date(value, field))


def add_days(day: date, days: int) -> str:
    """ISO date ``days`` after ``day``; month/leap boundaries exact."""
    require_int(days, "interval_days", minimum=1, maximum=MAX_INTERVAL_DAYS)
    return (day + timedelta(days=days)).isoformat()


def interval_days(value: int) -> int:
    return require_int(value, "interval_days", minimum=1, maximum=MAX_INTERVAL_DAYS)


def window_days(value: int) -> int:
    return require_int(value, "window_days", minimum=0, maximum=MAX_WINDOW_DAYS)



def check_transition(
    table: dict[str, tuple[str, ...]], entity: str, current: str, target: str
) -> None:
    if target not in table.get(current, ()):
        raise ConflictError(
            f"{entity} cannot move from {current} to {target}",
            detail=f"{current} -> {target}",
        )


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    detail: dict[str, object],
    at: str,
) -> None:
    append_audit(
        conn,
        actor=require_actor(actor),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail,
        at=at,
    )


def meta_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
        "updated_at": str(row["updated_at"]),
        "updated_by": str(row["updated_by"]),
    }


def total(store: Store, where: str, params: tuple[object, ...] = ()) -> int:
    row = store.query_one(f"SELECT COUNT(*) AS n FROM {where}", params)
    return int(str(row["n"])) if row else 0


def row_by_ref(
    conn: sqlite3.Connection, table: str, ref: str, entity: str
) -> dict[str, object]:
    cleaned = require_text(ref, f"{entity} ref", max_length=20)
    row = conn.execute(f"SELECT * FROM {table} WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=cleaned)
    return dict(row)


def paged(
    store: Store,
    *,
    table: str,
    filters: list[tuple[str, object]],
    sort: str,
    columns: dict[str, str],
    page: Page,
    view: Callable[[dict[str, object]], dict[str, object]],
    conditions: list[tuple[str, tuple[object, ...]]] | None = None,
) -> dict[str, object]:
    """One allow-listed, bound-parameter page; filters are ``col = ?``.

    ``conditions`` are fixed SQL fragments with bound parameters
    (e.g. ``("severity >= ?", (3,))``), never caller text.
    """
    field, descending = require_sort(sort, tuple(columns))
    parts = [f"{column} = ?" for column, _ in filters]
    params: tuple[object, ...] = tuple(value for _, value in filters)
    for fragment, values in conditions or []:
        parts.append(fragment)
        params += values
    clause = f" WHERE {' AND '.join(parts)}" if parts else ""
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT * FROM {table}{clause} ORDER BY {columns[field]} {direction},"
        " id DESC LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    items = [view(row) for row in rows]
    return page_of(items, total(store, table + clause, params), page)
