"""Arenas and hourly rates (migrations 50 and 54).

An arena is ``active``, ``maintenance``, or ``retired`` (terminal);
only active arenas take new bookings, series, or lesson links.
Rates are per arena and purpose in USD cents per hour plus tax bp;
bookings snapshot them, so changing a rate never rewrites a fee.
"""

from __future__ import annotations

import sqlite3

from hoofline.arena_common import (
    ARENA_STATUSES,
    ARENA_SURFACES,
    ARENA_TRANSITIONS,
    BOOKING_PURPOSES,
    MAX_CAPACITY,
    arena_view,
    audit,
    check_transition,
    fetch_ref,
    paged,
    rate_view,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
    total,
)
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, page_of, unique_ref, utc_now_iso
from hoofline.store import Store


def add_arena(
    store: Store,
    *,
    actor: str,
    name: str,
    surface: str,
    indoor: bool,
    capacity_horses: int,
) -> dict[str, object]:
    """Create an active arena with a fresh ``ARE-`` reference."""
    who = require_actor(actor)
    clean_name = require_text(name, "name", max_length=120)
    clean_surface = require_choice(surface, "surface", ARENA_SURFACES)
    if not isinstance(indoor, bool):
        raise ValidationError("indoor must be true or false", detail=repr(indoor))
    capacity = require_int(capacity_horses, "capacity_horses", minimum=1, maximum=MAX_CAPACITY)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        clash = conn.execute("SELECT ref FROM arenas WHERE name = ?", (clean_name,)).fetchone()
        if clash is not None:
            raise ConflictError("arena name already exists", detail=str(clash[0]))
        ref = unique_ref(conn, "arenas", "ARE")
        conn.execute(
            "INSERT INTO arenas (ref, name, surface, indoor, capacity_horses, status,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (ref, clean_name, clean_surface, int(indoor), capacity, stamp, who, stamp, who),
        )
        audit(conn, who, "arena.add", ref, {"name": clean_name}, stamp)
        return arena_view(fetch_ref(conn, "arena", ref))


def get_arena(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return arena_view(fetch_ref(conn, "arena", ref))


_SORTS = {"ref": "ref", "name": "name", "status": "status", "capacity_horses": "capacity_horses"}


def list_arenas(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    status: str | None = None,
    surface: str | None = None,
) -> dict[str, object]:
    """Paged arenas; optional exact status/surface filters."""
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", ARENA_STATUSES))
    if surface is not None:
        clauses.append("surface = ?")
        params.append(require_choice(surface, "surface", ARENA_SURFACES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = paged(
        store,
        select="SELECT *",
        from_where=f"arenas{where}",
        params=tuple(params),
        order="id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    return page_of(
        [arena_view(r) for r in rows], total(store, f"arenas{where}", tuple(params)), page
    )


def set_arena_status(store: Store, *, actor: str, ref: str, status: str) -> dict[str, object]:
    """Move active <-> maintenance, or retire; bookings are kept."""
    who = require_actor(actor)
    target = require_choice(status, "status", ARENA_STATUSES)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "arena", ref)
        check_transition(ARENA_TRANSITIONS, "arena", str(row["status"]), target)
        conn.execute(
            "UPDATE arenas SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (target, stamp, who, row["id"]),
        )
        audit(conn, who, f"arena.{target}", str(row["ref"]), {}, stamp)
        return arena_view(fetch_ref(conn, "arena", str(row["ref"])))


_RATE_SELECT = (
    "SELECT r.*, a.ref AS arena_ref, a.name AS arena_name"
    " FROM arena_rates r JOIN arenas a ON a.id = r.arena_id"
)


def _rate_row(conn: sqlite3.Connection, arena_id: int, purpose: str) -> dict[str, object]:
    row = conn.execute(
        _RATE_SELECT + " WHERE r.arena_id = ? AND r.purpose = ?", (arena_id, purpose)
    ).fetchone()
    if row is None:
        raise RuntimeError("expected row not found")
    return dict(row)


def set_arena_rate(
    store: Store,
    *,
    actor: str,
    arena_ref: str,
    purpose: str,
    hourly_cents: int,
    tax_bp: int,
) -> dict[str, object]:
    """Create or update one purpose rate; bookings keep snapshots."""
    who = require_actor(actor)
    clean_purpose = require_choice(purpose, "purpose", BOOKING_PURPOSES)
    hourly = require_money_cents(hourly_cents, "hourly_cents")
    tax = require_int(tax_bp, "tax_bp", minimum=0, maximum=10000)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        arena = fetch_ref(conn, "arena", arena_ref)
        if arena["status"] == "retired":
            raise ConflictError("retired arena takes no rates", detail=str(arena["ref"]))
        conn.execute(
            "INSERT INTO arena_rates (arena_id, purpose, hourly_cents, tax_bp,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(arena_id, purpose) DO UPDATE SET"
            " hourly_cents = excluded.hourly_cents, tax_bp = excluded.tax_bp,"
            " updated_at = excluded.updated_at, updated_by = excluded.updated_by",
            (arena["id"], clean_purpose, hourly, tax, stamp, who, stamp, who),
        )
        audit(conn, who, "arena.rate_set", str(arena["ref"]), {"purpose": clean_purpose}, stamp)
        return rate_view(_rate_row(conn, int(str(arena["id"])), clean_purpose))


_RATE_SORTS = {"purpose": "r.purpose", "hourly_cents": "r.hourly_cents", "arena": "a.name"}


def list_arena_rates(
    store: Store,
    *,
    page: Page,
    sort: str = "purpose",
    arena_ref: str | None = None,
    purpose: str | None = None,
) -> dict[str, object]:
    """Paged rates; optional arena/purpose exact filters."""
    clauses: list[str] = []
    params: list[object] = []
    if arena_ref is not None:
        clauses.append("a.ref = ?")
        params.append(require_text(arena_ref, "arena ref", max_length=20))
    if purpose is not None:
        clauses.append("r.purpose = ?")
        params.append(require_choice(purpose, "purpose", BOOKING_PURPOSES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    from_where = f"arena_rates r JOIN arenas a ON a.id = r.arena_id{where}"
    rows = paged(
        store,
        select="SELECT r.*, a.ref AS arena_ref, a.name AS arena_name",
        from_where=from_where,
        params=tuple(params),
        order="r.id",
        page=page,
        sort=sort,
        sorts=_RATE_SORTS,
    )
    return page_of([rate_view(r) for r in rows], total(store, from_where, tuple(params)), page)
