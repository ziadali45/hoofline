"""Arena booking list, timetable, metrics, and health invariants.

The timetable merges live bookings, active blocks, and linked
lessons overlapping one UTC date, ordered by start. Metrics count
overlapping live use and hard-capacity violations as invariants:
either one makes the arena health check an error, and holds past
their 48h expiry awaiting a sweep make it a warning.
"""

from __future__ import annotations

from datetime import date, timedelta

from hoofline.arena_bookings import BOOKING_FROM, BOOKING_SELECT, booking_view
from hoofline.arena_common import (
    BOOKING_PURPOSES,
    BOOKING_STATUSES,
    fetch_ref,
    paged,
    stamp,
    total,
)
from hoofline.records import Page, page_of, require_sort
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_choice, require_text

_SORTS = {"starts_at": "b.starts_at", "status": "b.status", "fee_cents": "b.fee_cents"}


def list_bookings(
    store: Store,
    *,
    page: Page,
    sort: str = "starts_at",
    arena_ref: str | None = None,
    owner_ref: str | None = None,
    status: str | None = None,
    purpose: str | None = None,
) -> dict[str, object]:
    """Paged bookings; optional arena/owner/status/purpose filters."""
    clauses: list[str] = []
    params: list[object] = []
    if arena_ref is not None:
        clauses.append("a.ref = ?")
        params.append(require_text(arena_ref, "arena ref", max_length=20))
    if owner_ref is not None:
        clauses.append("o.ref = ?")
        params.append(require_text(owner_ref, "owner ref", max_length=20))
    if status is not None:
        clauses.append("b.status = ?")
        params.append(require_choice(status, "status", BOOKING_STATUSES))
    if purpose is not None:
        clauses.append("b.purpose = ?")
        params.append(require_choice(purpose, "purpose", BOOKING_PURPOSES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    from_where = f"{BOOKING_FROM}{where}"
    rows = paged(
        store,
        select=BOOKING_SELECT,
        from_where=from_where,
        params=tuple(params),
        order="b.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    return page_of([booking_view(r) for r in rows], total(store, from_where, tuple(params)), page)


_TIMETABLE_SQL = (
    "SELECT 'booking' AS kind, ref, starts_at, ends_at, status,"
    " purpose AS detail FROM arena_bookings WHERE arena_id = ?"
    " AND status IN ('held', 'confirmed', 'completed')"
    " AND starts_at < ? AND ends_at > ?"
    " UNION ALL SELECT 'block', ref, starts_at, ends_at, status, kind"
    " FROM arena_blocks WHERE arena_id = ? AND status = 'active'"
    " AND starts_at < ? AND ends_at > ?"
    " UNION ALL SELECT 'lesson', l.ref, l.starts_at, l.ends_at, l.status,"
    " t.code FROM lessons l JOIN lesson_arena la ON la.lesson_id = l.id"
    " JOIN lesson_types t ON t.id = l.type_id WHERE la.arena_id = ?"
    " AND l.status IN ('booked', 'completed')"
    " AND l.starts_at < ? AND l.ends_at > ?"
)


def timetable(
    store: Store,
    *,
    arena_ref: str,
    on_date: str,
    page: Page,
    sort: str = "starts_at",
) -> dict[str, object]:
    """One UTC date's live arena use, ordered and paged."""
    day = parse_iso_date(on_date, "date")
    start = f"{day}T00:00:00Z"
    end = f"{(date.fromisoformat(day) + timedelta(days=1)).isoformat()}T00:00:00Z"
    field, descending = require_sort(sort, ("starts_at", "kind"))
    with store.transaction() as conn:
        arena = fetch_ref(conn, "arena", arena_ref)
        rows = conn.execute(_TIMETABLE_SQL, (arena["id"], end, start) * 3).fetchall()
    entries: list[dict[str, object]] = [
        {
            "kind": str(r[0]),
            "ref": str(r[1]),
            "starts_at": str(r[2]),
            "ends_at": str(r[3]),
            "status": str(r[4]),
            "detail": str(r[5]),
        }
        for r in rows
    ]
    entries.sort(
        key=lambda e: (str(e[field]), str(e["starts_at"]), str(e["ref"])), reverse=descending
    )
    page_rows = entries[page.offset : page.offset + page.limit]
    result = page_of(page_rows, len(entries), page)
    result.update({"arena_ref": str(arena["ref"]), "date": day})
    return result


def _sum(store: Store, sql: str, params: tuple[object, ...] = ()) -> int:
    row = store.query_one(sql, params)
    return int(str(row["n"])) if row and row["n"] is not None else 0


def _by(store: Store, sql: str) -> dict[str, int]:
    return {str(r["k"]): int(str(r["n"])) for r in store.query(sql)}


def arena_metrics(store: Store, *, at: str | None = None) -> dict[str, object]:
    """Aggregate arena counters for health/metrics reporting."""
    stamp_now = stamp(at)
    live = "status IN ('held', 'confirmed', 'completed')"
    return {
        "arenas_total": total(store, "arenas"),
        "arenas_by_status": _by(
            store, "SELECT status AS k, COUNT(*) AS n FROM arenas GROUP BY status"
        ),
        "bookings_total": total(store, "arena_bookings"),
        "bookings_by_status": _by(
            store, "SELECT status AS k, COUNT(*) AS n FROM arena_bookings GROUP BY status"
        ),
        "bookings_by_purpose": _by(
            store, "SELECT purpose AS k, COUNT(*) AS n FROM arena_bookings GROUP BY purpose"
        ),
        "blocks_active": total(store, "arena_blocks WHERE status = 'active'"),
        "series_active": total(store, "booking_series WHERE status = 'active'"),
        "rates_total": total(store, "arena_rates"),
        "expired_holds_pending": _sum(
            store,
            "SELECT COUNT(*) AS n FROM arena_bookings"
            " WHERE status = 'held' AND hold_expires_at <= ?",
            (stamp_now,),
        ),
        "confirmed_fee_cents": _sum(
            store,
            "SELECT SUM(fee_cents) AS n FROM arena_bookings"
            " WHERE status IN ('confirmed', 'completed')",
        ),
        "confirmed_tax_cents": _sum(
            store,
            "SELECT SUM(tax_cents) AS n FROM arena_bookings"
            " WHERE status IN ('confirmed', 'completed')",
        ),
        "overlapping_live_bookings": _sum(
            store,
            "SELECT COUNT(*) AS n FROM arena_bookings a JOIN arena_bookings b"
            f" ON a.id < b.id AND a.arena_id = b.arena_id AND a.{live} AND b.{live}"
            " AND a.starts_at < b.ends_at AND b.starts_at < a.ends_at",
        ),
        "booking_block_overlaps": _sum(
            store,
            "SELECT COUNT(*) AS n FROM arena_bookings b JOIN arena_blocks k"
            " ON k.arena_id = b.arena_id AND k.status = 'active'"
            f" AND b.{live} AND b.starts_at < k.ends_at AND k.starts_at < b.ends_at",
        ),
        "booking_lesson_overlaps": _sum(
            store,
            "SELECT COUNT(*) AS n FROM arena_bookings b"
            " JOIN lesson_arena la ON la.arena_id = b.arena_id"
            " JOIN lessons l ON l.id = la.lesson_id"
            " AND l.status IN ('booked', 'completed')"
            f" AND b.{live} AND b.starts_at < l.ends_at AND l.starts_at < b.ends_at",
        ),
        "over_capacity_bookings": _sum(
            store,
            "SELECT COUNT(*) AS n FROM arena_bookings b JOIN arenas a ON a.id = b.arena_id"
            " WHERE b.purpose IN ('lesson', 'clinic', 'event')"
            f" AND b.{live} AND b.riders_count > a.capacity_horses",
        ),
    }


def arena_health(store: Store, *, at: str | None = None) -> dict[str, object]:
    """Invariant status/detail for the top-level health report."""
    metrics = arena_metrics(store, at=at)
    broken = sum(
        int(str(metrics[key]))
        for key in (
            "overlapping_live_bookings",
            "booking_block_overlaps",
            "booking_lesson_overlaps",
            "over_capacity_bookings",
        )
    )
    if broken:
        return {"status": "error", "detail": f"{broken} arena invariant violations"}
    pending = int(str(metrics["expired_holds_pending"]))
    if pending:
        return {"status": "warn", "detail": f"{pending} expired holds awaiting sweep"}
    by_status = metrics["arenas_by_status"]
    active = by_status.get("active", 0) if isinstance(by_status, dict) else 0
    return {
        "status": "ok",
        "detail": (
            f"{active} active arenas, {metrics['bookings_total']} bookings, "
            f"{metrics['blocks_active']} active blocks"
        ),
    }
