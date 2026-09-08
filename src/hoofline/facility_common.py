"""Shared helpers for facilities & maintenance (migrations 105-109).

Money is integer USD cents; dates are yard-local ``YYYY-MM-DD``
and timestamps UTC ISO with ``Z``. Every mutation runs in a
``BEGIN IMMEDIATE`` transaction (``Store.transaction``) with its
audit entry in the same commit, and names its actor. Enum tuples
live in the migration module; services import them from there so
the DDL CHECKs and validation can never drift. See
``docs/facilities.md``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date, timedelta

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import (
    Page,
    check_transition,
    choice_filters,
    fetch_by_ref,
    insert_meta_row,
    new_reference,
    page_of,
    paged,
    ref_name,
    require_sort,
    utc_now_iso,
    where_of,
)
from hoofline.records import fetch_joined as _fetch_joined
from hoofline.records import meta_view as meta
from hoofline.records import total as row_total
from hoofline.store import Store, domain_audit
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_money_cents,
    require_text,
)

__all__ = [
    "Page",
    "check_transition",
    "choice_filters",
    "meta",
    "new_reference",
    "utc_now_iso",
    "where_of",
]

# Explicit state machines: any pair not listed is a ConflictError.
ASSET_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("maintenance", "out_of_service", "retired"),
    "maintenance": ("active", "out_of_service", "retired"),
    "out_of_service": ("maintenance", "active", "retired"),
    "retired": (),
}
CONTRACTOR_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "archived"),
    "suspended": ("active", "archived"),
    "archived": (),
}
WORK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("scheduled", "cancelled"),
    "scheduled": ("open", "in_progress", "cancelled"),
    "in_progress": ("on_hold", "completed", "cancelled"),
    "on_hold": ("in_progress", "cancelled"),
    "completed": (),
    "cancelled": (),
}
WORK_LIVE = ("open", "scheduled", "in_progress", "on_hold")
INSURANCE_WARN_DAYS, FAIL_DUE_DAYS = 30, 7


audit = domain_audit("facility")

_TABLES = {
    "facility asset": "facility_assets",
    "contractor": "facility_contractors",
    "work order": "facility_work_orders",
    "inspection": "facility_inspections",
    "facility cost": "facility_costs",
}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    return fetch_by_ref(conn, _TABLES, entity, ref)


def label(conn: sqlite3.Connection, table: str, row_id: object) -> tuple[str | None, str | None]:
    """``(ref, name)`` for a row id; ``(None, None)`` when unset."""
    return (None, None) if row_id is None else ref_name(conn, table, row_id)


def add_days(day: str, days: int) -> str:
    """ISO date ``days`` after ``day`` (negative moves backwards)."""
    base = date.fromisoformat(parse_iso_date(day, "day"))
    return (base + timedelta(days=days)).isoformat()


def days_between(start: str, end: str) -> int:
    """Signed whole days from ``start`` to ``end``."""
    first = date.fromisoformat(parse_iso_date(start, "start"))
    last = date.fromisoformat(parse_iso_date(end, "end"))
    return (last - first).days


def check_contractor_assignable(contractor: dict[str, object], scheduled_on: str) -> None:
    """Active contractor whose insurance covers the scheduled day.

    Suspended/archived contractors take no new work, and insurance
    expiring before the scheduled day refuses the assignment; a
    missing expiry means no insurance on file and also refuses.
    """
    if contractor["status"] != "active":
        raise ConflictError(
            f"{contractor['status']} contractor cannot take work", detail=str(contractor["ref"])
        )
    expires = contractor["insurance_expires_on"]
    if expires is None or str(expires) < scheduled_on:
        raise ConflictError(
            "contractor insurance does not cover scheduled_on", detail=str(contractor["ref"])
        )


def note_rule(note: str | None, *, required: bool, label: str) -> str | None:
    """A note that is mandatory exactly when ``required`` is true.

    The one spelling of the rule behind unsafe/out_of_service
    assets, cancellations, completions, and cost voids: missing
    when required and present when not are both conflicts, never
    silently dropped or defaulted.
    """
    clean = optional_text(note, "note", max_length=500)
    if required and clean is None:
        raise ConflictError(f"{label} requires a note")
    if not required and clean is not None:
        raise ConflictError(f"note is only for {label}")
    return clean


View = Callable[[dict[str, object]], dict[str, object]]


def get_view(store: Store, entity: str, ref: str, view: View) -> dict[str, object]:
    """One record by ref, rendered by its domain view."""
    with store.transaction() as conn:
        return view(fetch_ref(conn, entity, ref))


def paged_view(
    store: Store,
    *,
    alias: str,
    from_where: str,
    params: list[object],
    page: Page,
    sort: str,
    sorts: dict[str, str],
    view: View,
    select: str | None = None,
    where: str = "",
) -> dict[str, object]:
    """One allow-list-sorted page of views with its total.

    Without ``select`` the page is ``SELECT alias.*`` over
    ``from_where``; with it, ``select`` is a full joined SELECT,
    ``where`` its filter, and ``from_where`` only counts.
    """
    if select is None:
        rows = paged(
            store,
            select=f"SELECT {alias}.*",
            from_where=from_where,
            params=tuple(params),
            order=f"{alias}.id",
            page=page,
            sort=sort,
            sorts=sorts,
        )
    else:
        field, descending = require_sort(sort, tuple(sorts))
        direction = "DESC" if descending else "ASC"
        rows = store.query(
            select + where + f" ORDER BY {sorts[field]} {direction}, {alias}.id LIMIT ? OFFSET ?",
            (*params, page.limit, page.offset),
        )
    return page_of([view(row) for row in rows], row_total(store, from_where, tuple(params)), page)


def update_row(
    conn: sqlite3.Connection,
    table: str,
    row_id: object,
    fields: dict[str, object],
    *,
    stamp: str,
    actor: str,
) -> None:
    """Update static ``fields`` plus the updated stamp, bound params.

    Column names come only from static caller dicts, never from
    user text; values are always bound parameters.
    """
    assignments = ", ".join(f"{column} = ?" for column in fields)
    conn.execute(
        f"UPDATE {table} SET {assignments}, updated_at = ?, updated_by = ? WHERE id = ?",
        (*fields.values(), stamp, actor, row_id),
    )


def fetch_joined(
    conn: sqlite3.Connection,
    entity: str,
    ref: str,
    select: str,
    alias: str,
    tables: dict[str, str] | None = None,
) -> dict[str, object]:
    """Joined row by ref; the plain fetch raises NotFound first."""
    return _fetch_joined(conn, tables or _TABLES, entity, ref, select, alias)


def get_joined(
    store: Store,
    entity: str,
    ref: str,
    select: str,
    alias: str,
    view: View,
    tables: dict[str, str] | None = None,
) -> dict[str, object]:
    """One joined record by ref, rendered by its domain view."""
    with store.transaction() as conn:
        return view(fetch_joined(conn, entity, ref, select, alias, tables))


def view_of(
    conn: sqlite3.Connection,
    entity: str,
    ref: str,
    select: str,
    alias: str,
    view: View,
    tables: dict[str, str] | None = None,
) -> dict[str, object]:
    """Joined view by ref inside a transaction, spelled once."""
    return view(fetch_joined(conn, entity, ref, select, alias, tables))


def window_filter(
    clauses: list[str], params: list[object], column: str, from_on: str | None, to_on: str | None
) -> None:
    """Inclusive date-window clauses on one static column."""
    start = parse_iso_date(from_on, "from_on") if from_on is not None else None
    end = parse_iso_date(to_on, "to_on") if to_on is not None else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to_on must not precede from_on", detail=end)
    for op, value in ((">=", start), ("<=", end)):
        if value is not None:
            clauses.append(f"{column} {op} ?")
            params.append(value)


def list_joined(
    store: Store,
    *,
    alias: str,
    from_where: str,
    where: str,
    params: list[object],
    page: Page,
    sort: str,
    sorts: dict[str, str],
    select: str,
    view: View,
) -> dict[str, object]:
    """One joined page; the paged_view call spelled once."""
    return paged_view(
        store,
        alias=alias,
        from_where=from_where + where,
        params=params,
        page=page,
        sort=sort,
        sorts=sorts,
        select=select,
        where=where,
        view=view,
    )


def ref_filter(
    clauses: list[str], params: list[object], column: str, value: str | None, field: str
) -> None:
    """Append an exact ref filter when ``value`` is present."""
    if value is not None:
        clauses.append(f"{column} = ?")
        params.append(require_text(value, field, max_length=20))


def ref_filters(
    clauses: list[str], params: list[object], specs: tuple[tuple[str, str | None, str], ...]
) -> None:
    """Several exact ref filters, spelled once per listing."""
    for column, value, field in specs:
        ref_filter(clauses, params, column, value, field)


def listing(
    store: Store,
    *,
    alias: str,
    from_where: str,
    select: str,
    view: View,
    page: Page,
    sort: str,
    sorts: dict[str, str],
    choices: tuple[tuple[str, str | None, tuple[str, ...]], ...] = (),
    refs: tuple[tuple[str, str | None, str], ...] = (),
    window: tuple[str, str | None, str | None] | None = None,
    before: tuple[str, str | None, str] | None = None,
    extra: tuple[list[str], list[object]] | None = None,
) -> dict[str, object]:
    """One joined listing: choice/ref/date filters, then the page."""
    clauses, params = choice_filters(choices)
    ref_filters(clauses, params, refs)
    if window is not None:
        window_filter(clauses, params, *window)
    if before is not None:
        before_filter(clauses, params, *before)
    if extra is not None:
        clauses += extra[0]
        params += extra[1]
    return list_joined(
        store,
        alias=alias,
        from_where=from_where,
        where=where_of(clauses),
        params=params,
        page=page,
        sort=sort,
        sorts=sorts,
        select=select,
        view=view,
    )


def parse_today(today: str | None) -> str | None:
    """Validated explicit today, or None when not supplied."""
    return parse_iso_date(today, "today") if today is not None else None


def label_fields(row: dict[str, object], prefix: str) -> dict[str, object]:
    """``{prefix_ref, prefix_name}`` from a joined row's columns."""
    return {f"{prefix}_ref": row.get(f"{prefix}_ref"), f"{prefix}_name": row.get(f"{prefix}_name")}


def labelled(alias: str, prefix: str) -> str:
    """``alias.ref/name AS prefix_ref/prefix_name`` select columns."""
    return f"{alias}.ref AS {prefix}_ref, {alias}.name AS {prefix}_name"


def join_horse(alias: str, fk_column: str) -> str:
    """Join horses under ``alias`` on a static FK column fragment."""
    return f" JOIN horses {alias} ON {alias}.id = {fk_column}"


def joined_select(table: str, alias: str, extra: str = "") -> tuple[str, str]:
    """(from_where, select) joining horse and professional labels."""
    from_where = (f"{table} {alias}" + join_horse("h", f"{alias}.horse_id")
                  + f" JOIN professionals p ON p.id = {alias}.professional_id")
    select = (f"SELECT {alias}.*, " + labelled("h", "horse") + ", "
              + labelled("p", "professional") + f"{extra} FROM {from_where}")
    return from_where, select


def positive_cents(value: int, field: str) -> int:
    """USD cents that must be strictly positive, never clamped."""
    cents = require_money_cents(value, field)
    if cents == 0:
        raise ValidationError(f"{field} must be positive", detail="0")
    return cents


def insert(conn: sqlite3.Connection, table: str, values: dict[str, object],
           actor: str, stamp: str) -> int:
    """Insert one meta-stamped row; static table/columns, bound values."""
    return insert_meta_row(conn, table, values, actor, at=stamp)


def require_status(row: dict[str, object], entity: str, expected: str) -> None:
    """Conflict unless the row is in exactly ``expected`` status."""
    if row["status"] != expected:
        raise ConflictError(f"{entity} is {row['status']}, not {expected}",
                            detail=str(row["ref"]))


def count(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> int:
    """One COUNT(*) with bound params, as int."""
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row else 0


def exists(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> bool:
    """True when a COUNT(*) query finds at least one row."""
    return count(conn, sql, params) > 0


def sum_cents(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> int:
    """One COALESCE(SUM(...), 0) cent total with bound params."""
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def required_note(note: str | None, label: str) -> str | None:
    """A mandatory note/reason, spelled once for every lifecycle."""
    return note_rule(note, required=True, label=label)


def before_filter(clauses: list[str], params: list[object], column: str,
                  value: str | None, field: str) -> None:
    """``column <= value`` clause when a cutoff date is present."""
    if value is not None:
        clauses.append(f"{column} <= ?")
        params.append(parse_iso_date(value, field))


def create_row(conn: sqlite3.Connection, table: str, values: dict[str, object],
               actor: str, stamp: str, action: str, ref: str,
               detail: dict[str, object], *,
               audit: Callable[..., None]) -> int:
    """Insert plus its audit entry, in the caller's transaction."""
    row_id = insert(conn, table, values, actor, stamp)
    audit(conn, actor, action, ref, detail, stamp)
    return row_id


def audited_update(conn: sqlite3.Connection, table: str, row_id: object,
                   fields: dict[str, object], actor: str, stamp: str,
                   audit: Callable[..., None], action: str, ref: str,
                   detail: dict[str, object] | None = None) -> None:
    """Update plus its audit entry, in the caller's transaction."""
    update_row(conn, table, row_id, fields, stamp=stamp, actor=actor)
    audit(conn, actor, action, ref, detail if detail is not None else dict(fields), stamp)


Moves = dict[str, tuple[str, dict[str, tuple[str, ...]]]]


def move(conn: sqlite3.Connection, entity: str, row: dict[str, object], target: str,
         fields: dict[str, object], actor: str, stamp: str, action: str,
         detail: dict[str, object], *, moves: Moves,
         audit: Callable[..., None]) -> None:
    """Checked status move plus audit, in the caller's transaction."""
    table, transitions = moves[entity]
    check_transition(transitions, entity, str(row["status"]), target)
    update_row(conn, table, row["id"], {"status": target, **fields},
               stamp=stamp, actor=actor)
    audit(conn, actor, action, str(row["ref"]),
          {"from": row["status"], "to": target, **detail}, stamp)
