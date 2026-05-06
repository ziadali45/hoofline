"""Base record helpers: UTC ISO timestamps, actor attribution, references,
and bounded pagination that rejects out-of-range requests, never clamps.
"""

from __future__ import annotations

import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.validation import (
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_int,
    require_text,
)

if TYPE_CHECKING:
    from hoofline.store import Store

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 500


def utc_now_iso() -> str:
    """Current UTC time as ISO text with a ``Z`` suffix."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def utc_today() -> str:
    """Current UTC date as ``YYYY-MM-DD``; callers echo it in payloads."""
    return datetime.now(timezone.utc).date().isoformat()


def stamp(at: str | None) -> str:
    """Explicit ISO timestamp normalized to UTC, else now (UTC ``Z``)."""
    return parse_iso_datetime(at, "at") if at is not None else utc_now_iso()


def parse_stamp(value: str, field: str) -> datetime:
    """Parse a stored UTC ISO timestamp into an aware datetime."""
    return datetime.fromisoformat(parse_iso_datetime(value, field).replace("Z", "+00:00"))


def format_stamp(moment: datetime) -> str:
    """Format an aware datetime as UTC ISO text with ``Z``."""
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_reference(prefix: str) -> str:
    """Human-facing reference like ``HRS-9F3K2Q``; prefix is validated."""
    cleaned = prefix.strip().upper()
    if not cleaned.isalpha() or not 2 <= len(cleaned) <= 5:
        raise ValidationError("reference prefix must be 2-5 letters", detail=prefix)
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    suffix = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"{cleaned}-{suffix}"


@dataclass(frozen=True)
class RecordMeta:
    """Attribution and timestamps every mutable record carries."""

    created_at: str
    created_by: str
    updated_at: str
    updated_by: str

    @classmethod
    def created(cls, actor: str, *, at: str | None = None) -> RecordMeta:
        stamp, who = at or utc_now_iso(), require_actor(actor)
        return cls(stamp, who, stamp, who)

    def touched(self, actor: str, *, at: str | None = None) -> RecordMeta:
        return replace(self, updated_at=at or utc_now_iso(), updated_by=require_actor(actor))


@dataclass(frozen=True)
class Page:
    """A validated page request; ``limit``/``offset`` feed bound SQL."""

    limit: int = DEFAULT_PAGE_SIZE
    offset: int = 0

    def __post_init__(self) -> None:
        require_int(self.limit, "limit", minimum=1, maximum=MAX_PAGE_SIZE)
        require_int(self.offset, "offset", minimum=0)


def require_sort(value: str, allowed: tuple[str, ...]) -> tuple[str, bool]:
    """Validate ``field`` or ``-field`` against an allow-list.

    Returns ``(field, descending)``. The field never reaches SQL as
    raw text: callers map it through their own column allow-list.
    """
    cleaned = value.strip()
    descending = cleaned.startswith("-")
    field = cleaned[1:] if descending else cleaned
    if field not in allowed:
        raise ValidationError(
            f"sort must be one of {', '.join(allowed)}",
            detail=value,
        )
    return field, descending


def fetch_by(conn: sqlite3.Connection, table: str, column: str,
             entity: str, value: str) -> dict[str, object]:
    """One row by a unique column; table/column are static caller code."""
    row = conn.execute(f"SELECT * FROM {table} WHERE {column} = ?", (value,)).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=value)
    return dict(row)


def ref_of(conn: sqlite3.Connection, table: str, row_id: object) -> str | None:
    """The human ref for a row id, or None when the row is gone."""
    row = conn.execute(f"SELECT ref FROM {table} WHERE id = ?", (row_id,)).fetchone()
    return str(row[0]) if row else None


def ref_name(conn: sqlite3.Connection, table: str,
             row_id: object) -> tuple[str | None, str | None]:
    """``(ref, name)`` for a row id, for child-record views."""
    row = conn.execute(f"SELECT ref, name FROM {table} WHERE id = ?", (row_id,)).fetchone()
    return (str(row[0]), str(row[1])) if row else (None, None)


def fetch_by_ref(conn: sqlite3.Connection, tables: dict[str, str],
                 entity: str, ref: str) -> dict[str, object]:
    """One row by human reference; ``tables`` is the caller's allow-list.

    The table name only ever comes from that static mapping, never
    from caller text; the ref itself is a bound parameter.
    """
    cleaned = require_text(ref, f"{entity} ref", max_length=20)
    return fetch_by(conn, tables[entity], "ref", entity, cleaned)


def fetch_joined_row(conn: sqlite3.Connection, select: str, from_where: str,
                     ref_column: str, entity: str, ref: str) -> dict[str, object]:
    """One joined row by reference; fragments are static caller code."""
    cleaned = require_text(ref, f"{entity} ref", max_length=20)
    row = conn.execute(f"{select} FROM {from_where} WHERE {ref_column} = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=cleaned)
    return dict(row)


def fetch_joined(conn: sqlite3.Connection, tables: dict[str, str], entity: str,
                 ref: str, select: str, alias: str) -> dict[str, object]:
    """Joined row by ref; the plain fetch raises NotFound first."""
    fetch_by_ref(conn, tables, entity, ref)
    row = conn.execute(select + f" WHERE {alias}.ref = ?", (ref.strip(),)).fetchone()
    return dict(row)


def usable_owner(conn: sqlite3.Connection, ref: str, activity: str) -> dict[str, object]:
    """Owner row by ref; archived owners cannot book ``activity``."""
    owner = fetch_by_ref(conn, {"owner": "owners"}, "owner", ref)
    if owner["status"] == "archived":
        raise ConflictError(f"archived owner cannot book {activity}", detail=str(owner["ref"]))
    return owner


def meta_view(row: dict[str, object]) -> dict[str, object]:
    """The created/updated attribution fields every view carries."""
    return {key: str(row[key]) for key in ("created_at", "created_by", "updated_at", "updated_by")}


def check_transition(table: dict[str, tuple[str, ...]], entity: str,
                     current: str, target: str) -> None:
    """Raise ConflictError naming from/to for any unlisted pair."""
    if target not in table.get(current, ()):
        raise ConflictError(f"{entity} cannot move from {current} to {target}",
                            detail=f"{current} -> {target}")


def choice_filters(
    filters: tuple[tuple[str, str | None, tuple[str, ...]], ...],
) -> tuple[list[str], list[object]]:
    """Exact-match WHERE clauses/params for validated choice filters.

    Each entry is ``(column, value, choices)``; ``None`` values are
    skipped, present values must be in ``choices``. Columns come
    from static caller code, values are always bound parameters.
    """
    clauses: list[str] = []
    params: list[object] = []
    for column, value, choices in filters:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(require_choice(value, column.rsplit(".", 1)[-1], choices))
    return clauses, params


def where_of(clauses: list[str]) -> str:
    """`` WHERE a AND b`` for clauses, or empty when unfiltered."""
    return f" WHERE {' AND '.join(clauses)}" if clauses else ""


def window_filter(clauses: list[str], params: list[object], column: str,
                  from_on: str | None, to_on: str | None) -> None:
    """Inclusive date-window clauses on one static column."""
    start = parse_iso_date(from_on, "from_on") if from_on is not None else None
    end = parse_iso_date(to_on, "to_on") if to_on is not None else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to_on must not precede from_on", detail=end)
    if start is not None:
        clauses.append(f"{column} >= ?")
        params.append(start)
    if end is not None:
        clauses.append(f"{column} <= ?")
        params.append(end)


def total(store: Store, from_where: str, params: tuple[object, ...] = ()) -> int:
    """Row count for a static ``FROM``/``WHERE`` fragment, bound params."""
    row = store.query_one(f"SELECT COUNT(*) AS n FROM {from_where}", params)
    return int(str(row["n"])) if row else 0


def paged(store: Store, *, select: str, from_where: str, params: tuple[object, ...],
          order: str, page: Page, sort: str, sorts: dict[str, str]) -> list[dict[str, object]]:
    """One allow-list-sorted page; sort column only from ``sorts``."""
    field, descending = require_sort(sort, tuple(sorts))
    direction = "DESC" if descending else "ASC"
    return store.query(
        f"{select} FROM {from_where} ORDER BY {sorts[field]} {direction}, {order} LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )


def scalar_int(store: Store, sql: str, params: tuple[object, ...] = ()) -> int:
    """One aggregate ``n`` column as int; SQL NULL/missing reads 0."""
    row = store.query_one(sql, params)
    return int(str(row["n"])) if row and row["n"] is not None else 0


def sum_sql(store: Store, expr_from: str) -> int:
    """``COALESCE(SUM(expr), 0)`` over a static ``expr FROM ...`` fragment."""
    expr, _, rest = expr_from.partition(" FROM ")
    return scalar_int(store, f"SELECT COALESCE(SUM({expr}), 0) AS n FROM {rest}")


def invariant_counts(store: Store, sql_map: dict[str, str]) -> dict[str, int]:
    """Named invariant counters from static COUNT SQL, spelled once."""
    return {name: scalar_int(store, sql) for name, sql in sql_map.items()}


def counts_by_status(store: Store, table: str, column: str = "status") -> dict[str, int]:
    """``{value: count}`` grouped by a static table/column from caller code."""
    rows = store.query(f"SELECT {column} AS v, COUNT(*) AS n FROM {table} GROUP BY {column}")
    return {str(row["v"]): int(str(row["n"])) for row in rows}


def table_present(store: Store, name: str) -> bool:
    """True when one table exists (its migration block has applied)."""
    row = store.query_one(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", (name,))
    return row is not None


def invariant_health(name: str, metrics: dict[str, object],
                     keys: tuple[str, ...]) -> dict[str, object] | None:
    """Error payload when any named invariant counter is non-zero."""
    broken = sum(int(str(metrics[key])) for key in keys)
    if broken:
        return {"status": "error", "detail": f"{broken} {name} invariant violations"}
    return None


def missing_health(name: str, *, status: str = "warn", **extra: object) -> dict[str, object]:
    """Health payload when a domain's tables are not migrated yet."""
    return {"status": status, "detail": f"{name} tables not migrated; run init", **extra}


def tables_present(store: Store, names: tuple[str, ...]) -> bool:
    """True when every named table exists."""
    rows = store.query("SELECT name FROM sqlite_master WHERE type = 'table'")
    present = {str(row["name"]) for row in rows}
    return all(name in present for name in names)


def page_of(rows: list[dict[str, object]], total: int, page: Page) -> dict[str, object]:
    """Wrap one page of row dicts with its total for JSON output."""
    require_int(total, "total", minimum=0)
    return {
        "items": rows,
        "total": total,
        "limit": page.limit,
        "offset": page.offset,
        "has_more": page.offset + len(rows) < total,
    }


def filtered_page(store: Store, *, table: str, clauses: list[str],
                  params: list[object], page: Page, sort: str,
                  sorts: dict[str, str], select: str = "SELECT *", order: str = "id",
                  view: Callable[[dict[str, object]], dict[str, object]],
                  ) -> dict[str, object]:
    """One filtered, allow-list-sorted page; shared by every list.

    ``table`` is a static caller fragment (a table or join), clause
    columns are static too, and every value is a bound parameter.
    """
    where = where_of(clauses)
    rows = paged(store, select=select, from_where=f"{table}{where}",
                 params=tuple(params), order=order, page=page, sort=sort, sorts=sorts)
    return page_of([view(row) for row in rows],
                   total(store, f"{table}{where}", tuple(params)), page)


def unique_ref(conn: sqlite3.Connection, table: str, prefix: str) -> str:
    """Allocate a reference unused in ``table`` (static caller code)."""
    for _ in range(5):
        ref = new_reference(prefix)
        clash = conn.execute(f"SELECT 1 FROM {table} WHERE ref = ?", (ref,)).fetchone()
        if clash is None:
            return ref
    raise ConflictError(f"could not allocate a unique {prefix} reference")


def insert_meta_row(conn: sqlite3.Connection, table: str,
                    values: dict[str, object], actor: str,
                    at: str | None = None) -> int:
    """Insert one row plus meta columns; returns the new id.

    Table/column names are static caller code; values are bound.
    """
    when, who = at or utc_now_iso(), require_actor(actor)
    columns = [*values, "created_at", "created_by", "updated_at", "updated_by"]
    marks = ", ".join("?" for _ in columns)
    cursor = conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})",
        (*values.values(), when, who, when, who))
    return int(cursor.lastrowid or 0)
