"""Shared helpers for lessons & instructors (migrations 45-49, group 8).

Money is integer USD cents, tax is integer basis points, and every
mutation runs in a ``BEGIN IMMEDIATE`` transaction with its audit
entry in the same commit. Lesson price/tax/duration are snapshots
taken at booking: later type changes never rewrite a booked lesson.
A package credit is reserved (``credits_used`` incremented) at
booking, finalized as consumed on completion/no-show, refunded on
a cancellation at least 24h before start, and forfeited inside
24h unless waived with a reason. See ``docs/lessons.md``.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.stock import round_half_up_div
from hoofline.store import Store, append_audit
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)

INSTRUCTOR_STATUSES = ("active", "inactive")
LESSON_STATUSES = ("booked", "completed", "cancelled", "no_show")
CREDIT_STATES = ("none", "reserved", "consumed", "refunded", "forfeited")

# Explicit state machines: any pair not listed is a ConflictError.
INSTRUCTOR_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("inactive",),
    "inactive": ("active",),
}
LESSON_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "booked": ("completed", "cancelled", "no_show"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}

MIN_DURATION_MIN, MAX_DURATION_MIN = 5, 480
MAX_RIDERS_LIMIT = 50
MAX_CREDITS = 1000
CANCEL_REFUND_HOURS = 24
_CODE = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,30}$")


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_id: str,
    detail: dict[str, object],
    stamp: str,
) -> None:
    append_audit(
        conn,
        actor=actor,
        action=action,
        entity_type="lesson",
        entity_id=entity_id,
        detail=detail,
        at=stamp,
    )


def check_transition(
    table: dict[str, tuple[str, ...]], entity: str, current: str, target: str
) -> None:
    if target not in table.get(current, ()):
        raise ConflictError(
            f"{entity} cannot move from {current} to {target}",
            detail=f"{current} -> {target}",
        )


def stamp(at: str | None) -> str:
    return parse_iso_datetime(at, "at") if at is not None else utc_now_iso()


def parse_stamp(value: str, field: str) -> datetime:
    return datetime.fromisoformat(parse_iso_datetime(value, field).replace("Z", "+00:00"))


def format_stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def ends_at(starts_at: str, duration_min: int) -> str:
    return format_stamp(parse_stamp(starts_at, "starts_at") + timedelta(minutes=duration_min))


def type_code(value: str) -> str:
    cleaned = require_text(value, "code", max_length=31).upper()
    if not _CODE.match(cleaned):
        raise ValidationError("code must be letters, digits, and dashes", detail=cleaned)
    return cleaned


_TABLES = {
    "instructor": "instructors",
    "lesson": "lessons",
    "owner": "owners",
    "horse": "horses",
    "package": "lesson_packages",
}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, f"{entity} ref", max_length=20)
    row = conn.execute(f"SELECT * FROM {_TABLES[entity]} WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=cleaned)
    return dict(row)


def fetch_type(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    cleaned = type_code(code)
    row = conn.execute("SELECT * FROM lesson_types WHERE code = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("lesson type not found", detail=cleaned)
    return dict(row)


def usable_owner(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    owner = fetch_ref(conn, "owner", ref)
    if owner["status"] == "archived":
        raise ConflictError("archived owner cannot book lessons", detail=str(owner["ref"]))
    return owner


def usable_horse(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    horse = fetch_ref(conn, "horse", ref)
    if horse["status"] in ("retired", "deceased"):
        raise ConflictError(
            f"{horse['status']} horse cannot take lessons", detail=str(horse["ref"])
        )
    return horse


def active_instructor(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    instructor = fetch_ref(conn, "instructor", ref)
    if instructor["status"] != "active":
        raise ConflictError("instructor is not active", detail=str(instructor["ref"]))
    return instructor


def meta(row: dict[str, object]) -> dict[str, object]:
    return {key: str(row[key]) for key in ("created_at", "created_by", "updated_at", "updated_by")}


def instructor_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "name": str(row["name"]),
        "qualifications": row["qualifications"],
        "hourly_cents": int(str(row["hourly_cents"])),
        "status": str(row["status"]),
        **meta(row),
    }


def type_view(row: dict[str, object]) -> dict[str, object]:
    price, tax_bp = int(str(row["price_cents"])), int(str(row["tax_bp"]))
    return {
        "id": int(str(row["id"])),
        "code": str(row["code"]),
        "name": str(row["name"]),
        "duration_min": int(str(row["duration_min"])),
        "price_cents": price,
        "max_riders": int(str(row["max_riders"])),
        "tax_bp": tax_bp,
        "tax_cents": round_half_up_div(price * tax_bp, 10000),
        "total_cents": price + round_half_up_div(price * tax_bp, 10000),
        **meta(row),
    }


def total(store: Store, from_where: str, params: tuple[object, ...] = ()) -> int:
    row = store.query_one(f"SELECT COUNT(*) AS n FROM {from_where}", params)
    return int(str(row["n"])) if row else 0


def paged(
    store: Store,
    *,
    select: str,
    from_where: str,
    params: tuple[object, ...],
    order: str,
    page: Page,
    sort: str,
    sorts: dict[str, str],
) -> list[dict[str, object]]:
    field, descending = require_sort(sort, tuple(sorts))
    direction = "DESC" if descending else "ASC"
    return store.query(
        f"{select} FROM {from_where} ORDER BY {sorts[field]} {direction}, {order}"
        " LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )


_LIVE = "status IN ('booked', 'completed') AND starts_at < ? AND ends_at > ?"


def check_instructor_free(
    conn: sqlite3.Connection, instructor_id: int, starts: str, ends: str
) -> None:
    row = conn.execute(
        f"SELECT ref FROM lessons WHERE instructor_id = ? AND {_LIVE}",
        (instructor_id, ends, starts),
    ).fetchone()
    if row is not None:
        raise ConflictError("instructor already has a lesson then", detail=str(row[0]))


def check_horse_free(
    conn: sqlite3.Connection,
    horse_id: int,
    starts: str,
    ends: str,
    *,
    exclude_lesson_id: int = 0,
) -> None:
    row = conn.execute(
        "SELECT ref FROM lessons WHERE horse_id = ? AND id != ?"
        f" AND {_LIVE}"
        " UNION SELECT l.ref FROM lessons l JOIN lesson_riders r ON r.lesson_id = l.id"
        " WHERE r.horse_id = ? AND l.id != ? AND l.status IN ('booked', 'completed')"
        " AND l.starts_at < ? AND l.ends_at > ? LIMIT 1",
        (horse_id, exclude_lesson_id, ends, starts, horse_id, exclude_lesson_id, ends, starts),
    ).fetchone()
    if row is not None:
        raise ConflictError("horse already has a lesson then", detail=str(row[0]))
