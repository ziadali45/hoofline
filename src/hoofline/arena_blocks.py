"""Arena blocks (migration 52): maintenance, events, closures.

A block reserves the arena without an owner or fee. Adding one
that overlaps a live booking, another active block, or a linked
lesson is a conflict, never a silent override; cancelling a block
frees its interval. Blocks may run up to seven days.
"""

from __future__ import annotations

import sqlite3

from hoofline.arena_common import (
    BLOCK_KINDS,
    BLOCK_STATUSES,
    BLOCK_TRANSITIONS,
    MAX_BLOCK_MIN,
    audit,
    check_arena_free,
    check_transition,
    clean_interval,
    fetch_ref,
    meta,
    paged,
    stamp,
    total,
)
from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, new_reference, page_of
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_text,
)

_SELECT = (
    "SELECT b.*, a.ref AS arena_ref, a.name AS arena_name"
    " FROM arena_blocks b JOIN arenas a ON a.id = b.arena_id"
)


def block_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "arena_ref": str(row["arena_ref"]),
        "arena_name": str(row["arena_name"]),
        "starts_at": str(row["starts_at"]),
        "ends_at": str(row["ends_at"]),
        "duration_min": int(str(row["duration_min"])),
        "kind": str(row["kind"]),
        "reason": str(row["reason"]),
        "status": str(row["status"]),
        "cancel_reason": row["cancel_reason"],
        **meta(row),
    }


def block_row(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "block ref", max_length=20)
    row = conn.execute(_SELECT + " WHERE b.ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("block not found", detail=cleaned)
    return dict(row)


def get_block(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return block_view(block_row(conn, ref))


def add_block(
    store: Store,
    *,
    actor: str,
    arena_ref: str,
    starts_at: str,
    ends_at: str,
    kind: str,
    reason: str,
    at: str | None = None,
) -> dict[str, object]:
    """Block an arena interval; overlap with live use conflicts."""
    who, stamp_now = require_actor(actor), stamp(at)
    starts, ends, minutes = clean_interval(starts_at, ends_at, max_minutes=MAX_BLOCK_MIN)
    clean_kind = require_choice(kind, "kind", BLOCK_KINDS)
    clean_reason = require_text(reason, "reason")
    with store.transaction() as conn:
        arena = fetch_ref(conn, "arena", arena_ref)
        if arena["status"] == "retired":
            raise ConflictError("retired arena takes no blocks", detail=str(arena["ref"]))
        check_arena_free(conn, int(str(arena["id"])), starts, ends)
        ref = new_reference("BLK")
        conn.execute(
            "INSERT INTO arena_blocks (ref, arena_id, starts_at, ends_at, duration_min,"
            " kind, reason, status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (
                ref,
                arena["id"],
                starts,
                ends,
                minutes,
                clean_kind,
                clean_reason,
                stamp_now,
                who,
                stamp_now,
                who,
            ),
        )
        audit(conn, who, "arena_block.add", ref, {"kind": clean_kind}, stamp_now)
        return block_view(block_row(conn, ref))


def cancel_block(
    store: Store,
    *,
    actor: str,
    ref: str,
    at: str | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """Cancel an active block, freeing its interval."""
    who, stamp_now = require_actor(actor), stamp(at)
    clean_reason = optional_text(reason, "reason")
    with store.transaction() as conn:
        row = block_row(conn, ref)
        check_transition(BLOCK_TRANSITIONS, "block", str(row["status"]), "cancelled")
        conn.execute(
            "UPDATE arena_blocks SET status = 'cancelled', cancel_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (clean_reason, stamp_now, who, row["id"]),
        )
        audit(
            conn, who, "arena_block.cancelled", str(row["ref"]), {"reason": clean_reason}, stamp_now
        )
        return block_view(block_row(conn, str(row["ref"])))


_SORTS = {"starts_at": "b.starts_at", "kind": "b.kind", "status": "b.status"}


def list_blocks(
    store: Store,
    *,
    page: Page,
    sort: str = "starts_at",
    arena_ref: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> dict[str, object]:
    """Paged blocks; optional arena/status/kind exact filters."""
    clauses: list[str] = []
    params: list[object] = []
    if arena_ref is not None:
        clauses.append("a.ref = ?")
        params.append(require_text(arena_ref, "arena ref", max_length=20))
    if status is not None:
        clauses.append("b.status = ?")
        params.append(require_choice(status, "status", BLOCK_STATUSES))
    if kind is not None:
        clauses.append("b.kind = ?")
        params.append(require_choice(kind, "kind", BLOCK_KINDS))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    from_where = f"arena_blocks b JOIN arenas a ON a.id = b.arena_id{where}"
    rows = paged(
        store,
        select="SELECT b.*, a.ref AS arena_ref, a.name AS arena_name",
        from_where=from_where,
        params=tuple(params),
        order="b.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    return page_of([block_view(r) for r in rows], total(store, from_where, tuple(params)), page)
