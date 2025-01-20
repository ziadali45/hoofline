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

import re
import sqlite3
from datetime import date, timedelta

from hoofline.arena_bookings import booking_row, booking_view, insert_booking
from hoofline.arena_common import (
    BOOKING_PURPOSES,
    MAX_DURATION_MIN,
    MAX_RIDERS,
    MAX_SERIES_OCCURRENCES,
    MIN_DURATION_MIN,
    SERIES_STATUSES,
    SERIES_TRANSITIONS,
    active_arena,
    add_minutes,
    arena_conflict,
    audit,
    check_capacity,
    check_transition,
    fetch_rate,
    fetch_ref,
    meta,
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
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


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


def occurrence_dates(weekday: int, from_date: str, to_date: str) -> list[date]:
    """Every ``weekday`` (Monday 0) in the inclusive date range."""
    start = date.fromisoformat(parse_iso_date(from_date, "from_date"))
    end = date.fromisoformat(parse_iso_date(to_date, "to_date"))
    if end < start:
        raise ValidationError("to_date is before from_date", detail=f"{start}..{end}")
    first = start + timedelta(days=(weekday - start.weekday()) % 7)
    dates: list[date] = []
    current = first
    while current <= end:
        dates.append(current)
        current += timedelta(days=7)
    if not dates:
        raise ValidationError("series range contains no such weekday", detail=f"weekday {weekday}")
    if len(dates) > MAX_SERIES_OCCURRENCES:
        raise ValidationError(
            "series has too many occurrences",
            detail=f"{len(dates)} > {MAX_SERIES_OCCURRENCES}",
        )
    return dates


def clean_start_time(value: str) -> str:
    cleaned = require_text(value, "start_time", max_length=5)
    if not _TIME.match(cleaned):
        raise ValidationError("start_time must be HH:MM (UTC)", detail=cleaned)
    return cleaned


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
