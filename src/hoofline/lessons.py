"""Lessons (migrations 47-48): booking, riders, lifecycle.

Booking runs in one ``BEGIN IMMEDIATE`` transaction that re-checks
rider capacity, instructor/horse overlap (half-open), and package
credit before inserting, so concurrent bookings cannot oversell.
Terminal lessons are immutable except notes.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import (
    CANCEL_REFUND_HOURS,
    LESSON_STATUSES,
    LESSON_TRANSITIONS,
    active_instructor,
    audit,
    check_horse_free,
    check_instructor_free,
    check_transition,
    ends_at,
    fetch_ref,
    fetch_type,
    meta,
    paged,
    parse_stamp,
    stamp,
    total,
    usable_horse,
    usable_owner,
)
from hoofline.lesson_packages import refund_credit, reserve_credit
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.stock import round_half_up_div
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_text,
)

RiderInput = tuple[str, str, str | None]

_SELECT = (
    "SELECT l.*, t.code AS type_code, i.ref AS instructor_ref, i.name AS instructor_name,"
    " h.ref AS horse_ref, p.ref AS package_ref FROM lessons l"
    " JOIN lesson_types t ON t.id = l.type_id"
    " JOIN instructors i ON i.id = l.instructor_id"
    " LEFT JOIN horses h ON h.id = l.horse_id"
    " LEFT JOIN lesson_packages p ON p.id = l.package_id"
)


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
        "starts_at": str(row["starts_at"]),
        "ends_at": str(row["ends_at"]),
        "duration_min": int(str(row["duration_min"])),
        "status": str(row["status"]),
        "price_cents": price,
        "tax_bp": int(str(row["tax_bp"])),
        "tax_cents": tax,
        "total_cents": price + tax,
        "credit_state": str(row["credit_state"]),
        "rider_count": len(riders),
        "riders": riders,
        "notes": row["notes"],
        "cancel_reason": row["cancel_reason"],
        **meta(row),
    }
