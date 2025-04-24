"""Weekly booking series (migration 53).

A series materializes individual confirmed bookings on one weekday
(Monday is 0) at a UTC ``HH:MM`` start time between ``from_date``
and ``to_date`` inclusive. Creation is atomic: without
``skip_conflicts`` any overlap rolls the whole series back; with
it, conflicting dates are skipped and each one is reported with
its conflict, never silently. Cancelling a series cancels its
held/confirmed bookings and keeps completed history.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.arena_bookings import booking_row, booking_view, insert_booking
from hoofline.arena_common import (
    BOOKING_PURPOSES,
    MAX_DURATION_MIN,
    MAX_RIDERS,
    MIN_DURATION_MIN,
    SERIES_STATUSES,
    SERIES_TRANSITIONS,
    active_arena,
    add_minutes,
    arena_conflict,
    audit,
    check_capacity,
    check_transition,
    clean_start_time,
    fetch_rate,
    fetch_ref,
    meta,
    occurrence_dates,
    paged,
    stamp,
    total,
    usable_owner,
)
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)

_SELECT = (
    "SELECT s.*, a.ref AS arena_ref, a.name AS arena_name, o.ref AS owner_ref"
    " FROM booking_series s JOIN arenas a ON a.id = s.arena_id"
    " JOIN owners o ON o.id = s.owner_id"
)


def series_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    counts = conn.execute(
        "SELECT status, COUNT(*) FROM arena_bookings WHERE series_id = ? GROUP BY status",
        (row["id"],),
    ).fetchall()
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "arena_ref": str(row["arena_ref"]),
        "arena_name": str(row["arena_name"]),
        "owner_ref": str(row["owner_ref"]),
        "purpose": str(row["purpose"]),
        "weekday": int(str(row["weekday"])),
        "start_time": str(row["start_time"]),
        "duration_min": int(str(row["duration_min"])),
        "from_date": str(row["from_date"]),
        "to_date": str(row["to_date"]),
        "riders_count": int(str(row["riders_count"])),
        "status": str(row["status"]),
        "bookings_by_status": {str(r[0]): int(r[1]) for r in counts},
        "cancel_reason": row["cancel_reason"],
        "notes": row["notes"],
        **meta(row),
    }


def series_row(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "series ref", max_length=20)
    row = conn.execute(_SELECT + " WHERE s.ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("series not found", detail=cleaned)
    return dict(row)


def get_series(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return series_view(conn, series_row(conn, ref))


def _materialize(
    conn: sqlite3.Connection,
    *,
    arena: dict[str, object],
    owner: dict[str, object],
    series_id: int,
    dates: list[date],
    start_time: str,
    duration_min: int,
    purpose: str,
    riders: int,
    rate: dict[str, object],
    notes: str | None,
    skip_conflicts: bool,
    stamp_now: str,
    who: str,
) -> tuple[list[str], list[dict[str, object]]]:
    created: list[str] = []
    skipped: list[dict[str, object]] = []
    for day in dates:
        starts = f"{day.isoformat()}T{start_time}:00Z"
        ends = add_minutes(starts, duration_min)
        conflict = arena_conflict(conn, int(str(arena["id"])), starts, ends)
        if conflict is not None:
            if not skip_conflicts:
                raise ConflictError(
                    "series occurrence conflicts; nothing created",
                    detail=f"{day.isoformat()}: {conflict}",
                )
            skipped.append({"date": day.isoformat(), "conflict": conflict})
            continue
        created.append(
            insert_booking(
                conn,
                arena=arena,
                owner=owner,
                series_id=series_id,
                starts=starts,
                ends=ends,
                minutes=duration_min,
                purpose=purpose,
                riders=riders,
                status="confirmed",
                rate=rate,
                notes=notes,
                stamp_now=stamp_now,
                who=who,
            )
        )
    return created, skipped


def create_series(
    store: Store,
    *,
    actor: str,
    arena_ref: str,
    owner_ref: str,
    purpose: str,
    weekday: int,
    start_time: str,
    duration_min: int,
    from_date: str,
    to_date: str,
    riders_count: int,
    skip_conflicts: bool = False,
    notes: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Create a series and its confirmed bookings in one transaction."""
    who, stamp_now = require_actor(actor), stamp(at)
    clean_purpose = require_choice(purpose, "purpose", BOOKING_PURPOSES)
    clean_weekday = require_int(weekday, "weekday", minimum=0, maximum=6)
    clean_time = clean_start_time(start_time)
    duration = require_int(
        duration_min, "duration_min", minimum=MIN_DURATION_MIN, maximum=MAX_DURATION_MIN
    )
    riders = require_int(riders_count, "riders_count", minimum=1, maximum=MAX_RIDERS)
    if not isinstance(skip_conflicts, bool):
        raise ValidationError("skip_conflicts must be true or false", detail=repr(skip_conflicts))
    clean_notes = optional_text(notes, "notes")
    clean_from = parse_iso_date(from_date, "from_date")
    clean_to = parse_iso_date(to_date, "to_date")
    dates = occurrence_dates(clean_weekday, clean_from, clean_to)
    with store.transaction() as conn:
        arena = active_arena(conn, arena_ref)
        owner = usable_owner(conn, owner_ref)
        check_capacity(arena, clean_purpose, riders)
        rate = fetch_rate(conn, int(str(arena["id"])), clean_purpose)
        ref = new_reference("SER")
        cur = conn.execute(
            "INSERT INTO booking_series (ref, arena_id, owner_id, purpose, weekday,"
            " start_time, duration_min, from_date, to_date, riders_count, status,"
            " notes, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)",
            (
                ref,
                arena["id"],
                owner["id"],
                clean_purpose,
                clean_weekday,
                clean_time,
                duration,
                clean_from,
                clean_to,
                riders,
                clean_notes,
                stamp_now,
                who,
                stamp_now,
                who,
            ),
        )
        assert cur.lastrowid is not None
        created, skipped = _materialize(
            conn,
            arena=arena,
            owner=owner,
            series_id=cur.lastrowid,
            dates=dates,
            start_time=clean_time,
            duration_min=duration,
            purpose=clean_purpose,
            riders=riders,
            rate=rate,
            notes=clean_notes,
            skip_conflicts=skip_conflicts,
            stamp_now=stamp_now,
            who=who,
        )
        audit(
            conn,
            who,
            "arena_series.create",
            ref,
            {"created": len(created), "skipped": len(skipped)},
            stamp_now,
        )
        view = series_view(conn, series_row(conn, ref))
        view["created"] = [booking_view(booking_row(conn, r)) for r in created]
        view["skipped"] = skipped
        return view


def cancel_series(
    store: Store,
    *,
    actor: str,
    ref: str,
    at: str | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """Cancel a series and its held/confirmed bookings atomically."""
    who, stamp_now = require_actor(actor), stamp(at)
    clean_reason = optional_text(reason, "reason")
    with store.transaction() as conn:
        row = series_row(conn, ref)
        check_transition(SERIES_TRANSITIONS, "series", str(row["status"]), "cancelled")
        cur = conn.execute(
            "UPDATE arena_bookings SET status = 'cancelled', hold_expires_at = NULL,"
            " cancel_reason = ?, updated_at = ?, updated_by = ?"
            " WHERE series_id = ? AND status IN ('held', 'confirmed')",
            (clean_reason, stamp_now, who, row["id"]),
        )
        conn.execute(
            "UPDATE booking_series SET status = 'cancelled', cancel_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (clean_reason, stamp_now, who, row["id"]),
        )
        detail = {"cancelled_bookings": cur.rowcount, "reason": clean_reason}
        audit(conn, who, "arena_series.cancelled", str(row["ref"]), detail, stamp_now)
        view = series_view(conn, series_row(conn, str(row["ref"])))
        view["cancelled_bookings"] = cur.rowcount
        return view


_SORTS = {"from_date": "s.from_date", "status": "s.status", "weekday": "s.weekday"}


def list_series(
    store: Store,
    *,
    page: Page,
    sort: str = "from_date",
    arena_ref: str | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """Paged series; optional arena/status exact filters."""
    clauses: list[str] = []
    params: list[object] = []
    if arena_ref is not None:
        clauses.append("a.ref = ?")
        params.append(require_text(arena_ref, "arena ref", max_length=20))
    if status is not None:
        clauses.append("s.status = ?")
        params.append(require_choice(status, "status", SERIES_STATUSES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    from_where = (
        "booking_series s JOIN arenas a ON a.id = s.arena_id"
        f" JOIN owners o ON o.id = s.owner_id{where}"
    )
    rows = paged(
        store,
        select="SELECT s.*, a.ref AS arena_ref, a.name AS arena_name, o.ref AS owner_ref",
        from_where=from_where,
        params=tuple(params),
        order="s.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    with store.transaction() as conn:
        views = [series_view(conn, row) for row in rows]
    return page_of(views, total(store, from_where, tuple(params)), page)
