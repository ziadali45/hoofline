"""Arena bookings (migration 51): hold, confirm, complete, cancel.

Booking runs in one ``BEGIN IMMEDIATE`` transaction that re-checks
arena status, owner, capacity, rate, and half-open overlap across
bookings, blocks, and linked lessons before inserting, so
concurrent bookings cannot double-book an arena. The hourly rate,
fee, and tax are snapshots in USD cents. A hold expires 48 hours
after creation unless confirmed; ``sweep_holds`` materializes the
expiry. Terminal bookings stay queryable and are never deleted.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from hoofline.arena_common import (
    BOOKING_PURPOSES,
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    HOLD_HOURS,
    MAX_RIDERS,
    active_arena,
    audit,
    check_arena_free,
    check_capacity,
    check_transition,
    clean_interval,
    fee_cents,
    fetch_rate,
    fetch_ref,
    format_stamp,
    meta,
    paged,
    parse_stamp,
    stamp,
    tax_cents,
    total,
    usable_owner,
)
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_int,
    require_text,
)

BOOKING_FROM = (
    "arena_bookings b JOIN arenas a ON a.id = b.arena_id"
    " JOIN owners o ON o.id = b.owner_id"
    " LEFT JOIN booking_series s ON s.id = b.series_id"
)
BOOKING_SELECT = (
    "SELECT b.*, a.ref AS arena_ref, a.name AS arena_name,"
    " a.capacity_horses AS arena_capacity, o.ref AS owner_ref, s.ref AS series_ref"
)
_SELECT = f"{BOOKING_SELECT} FROM {BOOKING_FROM}"


def booking_view(row: dict[str, object]) -> dict[str, object]:
    fee, tax = int(str(row["fee_cents"])), int(str(row["tax_cents"]))
    riders, capacity = int(str(row["riders_count"])), int(str(row["arena_capacity"]))
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "arena_ref": str(row["arena_ref"]),
        "arena_name": str(row["arena_name"]),
        "owner_ref": str(row["owner_ref"]),
        "series_ref": row["series_ref"],
        "starts_at": str(row["starts_at"]),
        "ends_at": str(row["ends_at"]),
        "duration_min": int(str(row["duration_min"])),
        "purpose": str(row["purpose"]),
        "riders_count": riders,
        "capacity_horses": capacity,
        "capacity_warning": riders > capacity,
        "status": str(row["status"]),
        "hourly_cents": int(str(row["hourly_cents"])),
        "fee_cents": fee,
        "tax_bp": int(str(row["tax_bp"])),
        "tax_cents": tax,
        "total_cents": fee + tax,
        "hold_expires_at": row["hold_expires_at"],
        "cancel_reason": row["cancel_reason"],
        "notes": row["notes"],
        **meta(row),
    }


def booking_row(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "booking ref", max_length=20)
    row = conn.execute(_SELECT + " WHERE b.ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("booking not found", detail=cleaned)
    return dict(row)


def get_booking(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return booking_view(booking_row(conn, ref))


def insert_booking(
    conn: sqlite3.Connection,
    *,
    arena: dict[str, object],
    owner: dict[str, object],
    series_id: int | None,
    starts: str,
    ends: str,
    minutes: int,
    purpose: str,
    riders: int,
    status: str,
    rate: dict[str, object],
    notes: str | None,
    stamp_now: str,
    who: str,
) -> str:
    """Insert one booking with fee/tax snapshots; caller checked overlap."""
    hourly, tax_bp = int(str(rate["hourly_cents"])), int(str(rate["tax_bp"]))
    fee = fee_cents(hourly, minutes)
    hold = None
    if status == "held":
        hold = format_stamp(parse_stamp(stamp_now, "at") + timedelta(hours=HOLD_HOURS))
    ref = new_reference("ABK")
    conn.execute(
        "INSERT INTO arena_bookings (ref, arena_id, owner_id, series_id, starts_at,"
        " ends_at, duration_min, purpose, riders_count, status, hourly_cents,"
        " fee_cents, tax_bp, tax_cents, hold_expires_at, notes, created_at,"
        " created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ref,
            arena["id"],
            owner["id"],
            series_id,
            starts,
            ends,
            minutes,
            purpose,
            riders,
            status,
            hourly,
            fee,
            tax_bp,
            tax_cents(fee, tax_bp),
            hold,
            notes,
            stamp_now,
            who,
            stamp_now,
            who,
        ),
    )
    return ref


def book_arena(
    store: Store,
    *,
    actor: str,
    arena_ref: str,
    owner_ref: str,
    starts_at: str,
    ends_at: str,
    purpose: str,
    riders_count: int,
    confirm: bool = False,
    notes: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Hold (default) or confirm one arena booking atomically."""
    who, stamp_now = require_actor(actor), stamp(at)
    starts, ends, minutes = clean_interval(starts_at, ends_at)
    clean_purpose = require_choice(purpose, "purpose", BOOKING_PURPOSES)
    riders = require_int(riders_count, "riders_count", minimum=1, maximum=MAX_RIDERS)
    if not isinstance(confirm, bool):
        raise ValidationError("confirm must be true or false", detail=repr(confirm))
    clean_notes = optional_text(notes, "notes")
    with store.transaction() as conn:
        arena = active_arena(conn, arena_ref)
        owner = usable_owner(conn, owner_ref)
        check_capacity(arena, clean_purpose, riders)
        rate = fetch_rate(conn, int(str(arena["id"])), clean_purpose)
        check_arena_free(conn, int(str(arena["id"])), starts, ends)
        status = "confirmed" if confirm else "held"
        ref = insert_booking(
            conn,
            arena=arena,
            owner=owner,
            series_id=None,
            starts=starts,
            ends=ends,
            minutes=minutes,
            purpose=clean_purpose,
            riders=riders,
            status=status,
            rate=rate,
            notes=clean_notes,
            stamp_now=stamp_now,
            who=who,
        )
        audit(conn, who, f"arena_booking.{status}", ref, {"purpose": clean_purpose}, stamp_now)
        return booking_view(booking_row(conn, ref))


def _move_booking(
    store: Store,
    *,
    actor: str,
    ref: str,
    target: str,
    at: str | None,
    reason: str | None = None,
) -> dict[str, object]:
    who, stamp_now = require_actor(actor), stamp(at)
    clean_reason = optional_text(reason, "reason")
    with store.transaction() as conn:
        row = booking_row(conn, ref)
        check_transition(BOOKING_TRANSITIONS, "booking", str(row["status"]), target)
        if target == "confirmed" and row["hold_expires_at"] is not None:
            if stamp_now >= str(row["hold_expires_at"]):
                raise ConflictError(
                    "hold has expired; sweep holds and book again",
                    detail=str(row["hold_expires_at"]),
                )
        conn.execute(
            "UPDATE arena_bookings SET status = ?, hold_expires_at = NULL,"
            " cancel_reason = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (target, clean_reason, stamp_now, who, row["id"]),
        )
        audit(
            conn,
            who,
            f"arena_booking.{target}",
            str(row["ref"]),
            {"reason": clean_reason},
            stamp_now,
        )
        return booking_view(booking_row(conn, str(row["ref"])))


def confirm_booking(
    store: Store, *, actor: str, ref: str, at: str | None = None
) -> dict[str, object]:
    return _move_booking(store, actor=actor, ref=ref, target="confirmed", at=at)


def complete_booking(
    store: Store, *, actor: str, ref: str, at: str | None = None
) -> dict[str, object]:
    return _move_booking(store, actor=actor, ref=ref, target="completed", at=at)


def cancel_booking(
    store: Store,
    *,
    actor: str,
    ref: str,
    at: str | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    return _move_booking(store, actor=actor, ref=ref, target="cancelled", at=at, reason=reason)


def sweep_holds(store: Store, *, actor: str, at: str | None = None) -> dict[str, object]:
    """Expire held bookings whose 48h hold has passed; audited each."""
    who, stamp_now = require_actor(actor), stamp(at)
    expired: list[str] = []
    with store.transaction() as conn:
        rows = conn.execute(
            "SELECT id, ref FROM arena_bookings WHERE status = 'held'"
            " AND hold_expires_at <= ? ORDER BY hold_expires_at, id",
            (stamp_now,),
        ).fetchall()
        for row in rows:
            conn.execute(
                "UPDATE arena_bookings SET status = 'expired', hold_expires_at = NULL,"
                " updated_at = ?, updated_by = ? WHERE id = ?",
                (stamp_now, who, row[0]),
            )
            audit(conn, who, "arena_booking.expired", str(row[1]), {}, stamp_now)
            expired.append(str(row[1]))
    return {"at": stamp_now, "expired": expired, "expired_count": len(expired)}
