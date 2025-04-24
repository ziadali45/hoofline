"""Lessons (migrations 47-48): booking, riders, lifecycle.

Booking runs in one ``BEGIN IMMEDIATE`` transaction that re-checks
rider capacity, instructor/horse overlap (half-open), package
credit, and optional arena overlap before inserting, so concurrent
bookings cannot oversell. Terminal lessons are immutable except
notes. The arena link lives in ``lesson_arena`` (migration 51).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from hoofline.arena_common import active_arena, check_arena_free, fetch_ref
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import (
    active_instructor,
    audit,
    check_horse_free,
    check_instructor_free,
    ends_at,
    fetch_type,
    meta,
    usable_horse,
    usable_owner,
)
from hoofline.lesson_packages import reserve_credit
from hoofline.records import new_reference, utc_now_iso
from hoofline.stock import round_half_up_div
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_datetime,
    require_actor,
    require_text,
)

RiderInput = tuple[str, str, str | None]

_COLUMNS = (
    "SELECT l.*, t.code AS type_code, i.ref AS instructor_ref, i.name AS instructor_name,"
    " h.ref AS horse_ref, p.ref AS package_ref, a.ref AS arena_ref"
)
_FROM = (
    "lessons l JOIN lesson_types t ON t.id = l.type_id"
    " JOIN instructors i ON i.id = l.instructor_id"
    " LEFT JOIN horses h ON h.id = l.horse_id"
    " LEFT JOIN lesson_packages p ON p.id = l.package_id"
    " LEFT JOIN lesson_arena la ON la.lesson_id = l.id"
    " LEFT JOIN arenas a ON a.id = la.arena_id"
)
_SELECT = f"{_COLUMNS} FROM {_FROM}"


def _riders(conn: sqlite3.Connection, lesson_id: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT r.id, o.ref AS owner_ref, r.rider_name, h.ref AS horse_ref"
        " FROM lesson_riders r JOIN owners o ON o.id = r.owner_id"
        " LEFT JOIN horses h ON h.id = r.horse_id WHERE r.lesson_id = ? ORDER BY r.id",
        (lesson_id,),
    ).fetchall()
    return [
        {
            "id": int(row[0]),
            "owner_ref": str(row[1]),
            "rider_name": str(row[2]),
            "horse_ref": row[3],
        }
        for row in rows
    ]


def _view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    price, tax = int(str(row["price_cents"])), int(str(row["tax_cents"]))
    riders = _riders(conn, int(str(row["id"])))
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "type_code": str(row["type_code"]),
        "instructor_ref": str(row["instructor_ref"]),
        "instructor_name": str(row["instructor_name"]),
        "horse_ref": row["horse_ref"],
        "package_ref": row["package_ref"],
        "arena_ref": row["arena_ref"],
        "starts_at": str(row["starts_at"]),
        "ends_at": str(row["ends_at"]),
        "duration_min": int(str(row["duration_min"])),
        "status": str(row["status"]),
        "price_cents": price,
        "tax_bp": int(str(row["tax_bp"])),
        "tax_cents": tax,
        "total_cents": price + tax,
        "instructor_hourly_cents": int(str(row["instructor_hourly_cents"])),
        "credit_state": str(row["credit_state"]),
        "rider_count": len(riders),
        "riders": riders,
        "notes": row["notes"],
        "cancel_reason": row["cancel_reason"],
        **meta(row),
    }


def _row_conn(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "lesson ref", max_length=20)
    row = conn.execute(_SELECT + " WHERE l.ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("lesson not found", detail=cleaned)
    return dict(row)


def get_lesson(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return _view(conn, _row_conn(conn, ref))


def _clean_riders(riders: Sequence[RiderInput]) -> list[RiderInput]:
    if isinstance(riders, (str, bytes)) or not riders:
        raise ValidationError("at least one rider is required")
    cleaned: list[RiderInput] = []
    seen: set[tuple[str, str]] = set()
    for owner_ref, rider_name, horse_ref in riders:
        owner = require_text(owner_ref, "owner ref", max_length=20)
        name = require_text(rider_name, "rider_name", max_length=120)
        horse = (
            require_text(horse_ref, "horse ref", max_length=20) if horse_ref is not None else None
        )
        if (owner, name) in seen:
            raise ConflictError("duplicate rider on lesson", detail=f"{owner}:{name}")
        seen.add((owner, name))
        cleaned.append((owner, name, horse))
    return cleaned


ResolvedRider = tuple[dict[str, object], str, dict[str, object] | None]


def _resolve_riders(
    conn: sqlite3.Connection, riders: list[RiderInput]
) -> tuple[list[ResolvedRider], set[int]]:
    resolved: list[ResolvedRider] = []
    horse_ids: set[int] = set()
    for owner_ref, rider_name, horse_ref in riders:
        owner = usable_owner(conn, owner_ref)
        horse = usable_horse(conn, horse_ref) if horse_ref is not None else None
        if horse:
            horse_ids.add(int(str(horse["id"])))
        resolved.append((owner, rider_name, horse))
    return resolved, horse_ids


def _insert_riders(
    conn: sqlite3.Connection,
    lesson_id: int,
    resolved: list[ResolvedRider],
    stamp_now: str,
    who: str,
) -> None:
    for owner, rider_name, horse in resolved:
        conn.execute(
            "INSERT INTO lesson_riders (lesson_id, owner_id, rider_name, horse_id,"
            " created_at, created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                lesson_id,
                owner["id"],
                rider_name,
                horse["id"] if horse else None,
                stamp_now,
                who,
                stamp_now,
                who,
            ),
        )


def book_lesson(
    store: Store,
    *,
    actor: str,
    type_code: str,
    instructor_ref: str,
    starts_at: str,
    riders: Sequence[RiderInput],
    horse_ref: str | None = None,
    package_ref: str | None = None,
    arena_ref: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Book a lesson, snapshotting price/tax/duration from the type."""
    who, starts = require_actor(actor), parse_iso_datetime(starts_at, "starts_at")
    clean_riders, clean_notes = _clean_riders(riders), optional_text(notes, "notes")
    stamp_now = utc_now_iso()
    with store.transaction() as conn:
        lesson_type = fetch_type(conn, type_code)
        instructor = active_instructor(conn, instructor_ref)
        if len(clean_riders) > int(str(lesson_type["max_riders"])):
            raise ConflictError(
                "riders exceed lesson type capacity",
                detail=f"{len(clean_riders)} > {lesson_type['max_riders']}",
            )
        ends = ends_at(starts, int(str(lesson_type["duration_min"])))
        check_instructor_free(conn, int(str(instructor["id"])), starts, ends)
        horse = usable_horse(conn, horse_ref) if horse_ref is not None else None
        resolved, horse_ids = _resolve_riders(conn, clean_riders)
        if horse:
            horse_ids.add(int(str(horse["id"])))
        for horse_id in sorted(horse_ids):
            check_horse_free(conn, horse_id, starts, ends)
        arena = active_arena(conn, arena_ref) if arena_ref is not None else None
        if arena is not None:
            if len(clean_riders) > int(str(arena["capacity_horses"])):
                raise ConflictError(
                    "riders exceed arena capacity",
                    detail=f"{len(clean_riders)} > {arena['capacity_horses']}",
                )
            check_arena_free(conn, int(str(arena["id"])), starts, ends)
        package = None
        if package_ref is not None:
            package = reserve_credit(
                conn,
                package_ref=package_ref,
                owner_ids={int(str(o["id"])) for o, _, _ in resolved},
                type_id=int(str(lesson_type["id"])),
                lesson_date=starts[:10],
                stamp=stamp_now,
                actor=who,
            )
        price, tax_bp = int(str(lesson_type["price_cents"])), int(str(lesson_type["tax_bp"]))
        ref = new_reference("LES")
        cur = conn.execute(
            "INSERT INTO lessons (ref, type_id, instructor_id, horse_id, package_id,"
            " starts_at, ends_at, duration_min, status, price_cents, tax_bp, tax_cents,"
            " instructor_hourly_cents, credit_state, notes, created_at, created_by,"
            " updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ref,
                lesson_type["id"],
                instructor["id"],
                horse["id"] if horse else None,
                package["id"] if package else None,
                starts,
                ends,
                lesson_type["duration_min"],
                price,
                tax_bp,
                round_half_up_div(price * tax_bp, 10000),
                instructor["hourly_cents"],
                "reserved" if package else "none",
                clean_notes,
                stamp_now,
                who,
                stamp_now,
                who,
            ),
        )
        assert cur.lastrowid is not None
        _insert_riders(conn, cur.lastrowid, resolved, stamp_now, who)
        if arena is not None:
            conn.execute(
                "INSERT INTO lesson_arena (lesson_id, arena_id, created_at, created_by,"
                " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?)",
                (cur.lastrowid, arena["id"], stamp_now, who, stamp_now, who),
            )
        detail = {"riders": len(resolved), "arena_ref": arena_ref}
        audit(conn, who, "lesson.book", ref, detail, stamp_now)
        return _view(conn, _row_conn(conn, ref))


def add_rider(
    store: Store,
    *,
    actor: str,
    ref: str,
    owner_ref: str,
    rider_name: str,
    horse_ref: str | None = None,
) -> dict[str, object]:
    """Add one rider to a booked lesson; capacity checked in-transaction."""
    who = require_actor(actor)
    clean = _clean_riders([(owner_ref, rider_name, horse_ref)])
    stamp_now = utc_now_iso()
    with store.transaction() as conn:
        lesson = _row_conn(conn, ref)
        if lesson["status"] != "booked":
            raise ConflictError(
                f"cannot add rider to {lesson['status']} lesson", detail=str(lesson["ref"])
            )
        lesson_type = fetch_type(conn, str(lesson["type_code"]))
        count = conn.execute(
            "SELECT COUNT(*) FROM lesson_riders WHERE lesson_id = ?", (lesson["id"],)
        ).fetchone()[0]
        if int(count) >= int(str(lesson_type["max_riders"])):
            raise ConflictError(
                "lesson is at rider capacity", detail=f"{count} >= {lesson_type['max_riders']}"
            )
        if lesson["arena_ref"] is not None:
            arena = fetch_ref(conn, "arena", str(lesson["arena_ref"]))
            if int(count) >= int(str(arena["capacity_horses"])):
                raise ConflictError(
                    "lesson is at arena capacity",
                    detail=f"{count} >= {arena['capacity_horses']}",
                )
        resolved, horse_ids = _resolve_riders(conn, clean)
        for horse_id in sorted(horse_ids):
            check_horse_free(
                conn,
                horse_id,
                str(lesson["starts_at"]),
                str(lesson["ends_at"]),
                exclude_lesson_id=int(str(lesson["id"])),
            )
        try:
            _insert_riders(conn, int(str(lesson["id"])), resolved, stamp_now, who)
        except sqlite3.IntegrityError:
            raise ConflictError("duplicate rider on lesson", detail=clean[0][1]) from None
        audit(conn, who, "lesson.add_rider", str(lesson["ref"]), {"rider": clean[0][1]}, stamp_now)
        return _view(conn, _row_conn(conn, ref))
