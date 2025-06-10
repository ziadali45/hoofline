"""Shared helpers for transport & box hire (migrations 60-64).

Money is integer USD cents and distance is integer tenths of a
kilometre; the mileage charge is
``round_half_up(per_km_cents * total_km_x10 / 10)`` computed in
integers, never floats. Every mutation runs in a ``BEGIN IMMEDIATE``
transaction with its audit entry in the same commit. Overlap checks
use half-open intervals ``[starts_at, ends_at)``: touching endpoints
do not conflict, and cancelled/no-show bookings free their slot.
See ``docs/transport.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import check_transition, format_stamp, meta, parse_stamp, stamp
from hoofline.stock import round_half_up_div
from hoofline.store import append_audit
from hoofline.validation import require_int, require_text

__all__ = ["check_transition", "format_stamp", "parse_stamp", "stamp"]

VEHICLE_KINDS = ("lorry", "trailer")
VEHICLE_STATUSES = ("active", "maintenance", "retired")
HIRE_BOX_STATUSES = ("available", "maintenance", "retired")
PURPOSES = ("show", "vet", "move", "hire")
BOOKING_STATUSES = (
    "requested",
    "confirmed",
    "in_transit",
    "completed",
    "cancelled",
    "no_show",
)
CHARGE_CODES = ("share", "cancellation_fee", "no_show_fee")
DRIVER_ROLES = ("manager", "instructor")

# Explicit state machines: any pair not listed is a ConflictError.
VEHICLE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("maintenance", "retired"),
    "maintenance": ("active", "retired"),
    "retired": (),
}
HIRE_BOX_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "available": ("maintenance", "retired"),
    "maintenance": ("available", "retired"),
    "retired": (),
}
BOOKING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("confirmed", "cancelled"),
    "confirmed": ("in_transit", "cancelled", "no_show"),
    "in_transit": ("completed",),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}

MAX_VEHICLE_CAPACITY = 20
MAX_HIRE_BOX_CAPACITY = 4
MAX_DISTANCE_KM_X10 = 100_000
FREE_CANCEL_HOURS = 48
LATE_CANCEL_BP = 5_000
NO_SHOW_BP = 10_000
# Bookings that still occupy their vehicle/horses/boxes.
LIVE_STATUSES = ("requested", "confirmed", "in_transit", "completed")


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_id: str,
    detail: dict[str, object],
    at: str,
) -> None:
    """Audit one transport mutation inside its transaction."""
    append_audit(
        conn,
        actor=actor,
        action=action,
        entity_type="transport",
        entity_id=entity_id,
        detail=detail,
        at=at,
    )


def hire_days(starts_at: str, ends_at: str) -> int:
    """Whole hire days spanned, rounding any part-day up (min 1)."""
    seconds = int(
        (parse_stamp(ends_at, "ends_at") - parse_stamp(starts_at, "starts_at")).total_seconds()
    )
    if seconds <= 0:
        raise ValidationError("ends_at must be after starts_at", detail=ends_at)
    return max(1, -(-seconds // 86_400))


_TABLES = {
    "vehicle": "vehicles",
    "hire box": "hire_boxes",
    "transport booking": "transport_bookings",
    "owner": "owners",
    "horse": "horses",
}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, f"{entity} ref", max_length=20)
    row = conn.execute(f"SELECT * FROM {_TABLES[entity]} WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=cleaned)
    return dict(row)


def meta_tuple(stamp: str, who: str) -> tuple[str, str, str, str]:
    """``created_at/by, updated_at/by`` values for one insert."""
    return stamp, who, stamp, who


def vehicle_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "name": str(row["name"]),
        "kind": str(row["kind"]),
        "capacity_horses": int(str(row["capacity_horses"])),
        "plate": str(row["plate"]),
        "status": str(row["status"]),
        "base_cents": int(str(row["base_cents"])),
        "per_km_cents": int(str(row["per_km_cents"])),
        **meta(row),
    }


def hire_box_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "name": str(row["name"]),
        "capacity_horses": int(str(row["capacity_horses"])),
        "daily_cents": int(str(row["daily_cents"])),
        "status": str(row["status"]),
        **meta(row),
    }


def mileage_cents(per_km_cents: int, total_km_x10: int) -> int:
    """``round_half_up(per_km_cents * total_km_x10 / 10)``, exact.

    Distance is tenths of a kilometre, so a 12.5 km leg at 80 cents
    per km is ``round_half_up(80 * 125 / 10) = 1000`` cents; a half
    cent (e.g. 85 * 1 / 10 = 8.5) rounds up to 9.
    """
    require_int(per_km_cents, "per_km_cents", minimum=0)
    require_int(total_km_x10, "total_km_x10", minimum=0)
    return round_half_up_div(per_km_cents * total_km_x10, 10)


def bp_share_cents(amount_cents: int, bp: int) -> int:
    """Basis-point share of a non-negative amount, half-up.

    ``(amount * bp + 5000) // 10000``: the stored bp is what a
    reprint uses, so fees never drift from the rule that made them.
    """
    require_int(amount_cents, "amount_cents", minimum=0)
    require_int(bp, "bp", minimum=0, maximum=10_000)
    return (amount_cents * bp + 5_000) // 10_000


def split_cents(total_cents: int, owner_refs: list[str]) -> list[tuple[str, int]]:
    """Split equally among owners; remainder to the first by ref.

    Deterministic and documented: owners are sorted by ref, each
    gets ``total // n``, and the first owner in ref order also gets
    the ``total % n`` remainder cents, so shares always sum exactly
    to the total. Duplicate refs collapse to one share.
    """
    require_int(total_cents, "total_cents", minimum=0)
    refs = sorted(set(owner_refs))
    if not refs:
        raise ValidationError("split needs at least one owner")
    base, remainder = divmod(total_cents, len(refs))
    return [(ref, base + (remainder if index == 0 else 0)) for index, ref in enumerate(refs)]


def cancellation_bp(starts_at: str, at: str) -> int:
    """Fee bp for cancelling at ``at``: free at/over 48h before start."""
    from datetime import timedelta

    start = parse_stamp(starts_at, "starts_at")
    moment = parse_stamp(at, "at")
    if moment <= start - timedelta(hours=FREE_CANCEL_HOURS):
        return 0
    return LATE_CANCEL_BP


_LIVE = "status IN ('requested', 'confirmed', 'in_transit', 'completed')"
_OVERLAP = "starts_at < ? AND ends_at > ?"


def _clash(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> str | None:
    row = conn.execute(sql, params).fetchone()
    return str(row[0]) if row is not None else None


def check_vehicle_free(
    conn: sqlite3.Connection,
    vehicle_id: int,
    starts: str,
    ends: str,
    *,
    exclude_booking_id: int = 0,
) -> None:
    ref = _clash(
        conn,
        f"SELECT ref FROM transport_bookings WHERE vehicle_id = ? AND id != ?"
        f" AND {_LIVE} AND {_OVERLAP} LIMIT 1",
        (vehicle_id, exclude_booking_id, ends, starts),
    )
    if ref is not None:
        raise ConflictError("vehicle already booked then", detail=ref)


def check_horse_free(
    conn: sqlite3.Connection, horse_id: int, starts: str, ends: str, *, exclude_booking_id: int = 0
) -> None:
    ref = _clash(
        conn,
        "SELECT b.ref FROM transport_bookings b"
        " JOIN booking_horses h ON h.booking_id = b.id"
        f" WHERE h.horse_id = ? AND b.id != ? AND b.{_LIVE}"
        " AND b.starts_at < ? AND b.ends_at > ? LIMIT 1",
        (horse_id, exclude_booking_id, ends, starts),
    )
    if ref is not None:
        raise ConflictError("horse already travelling then", detail=ref)


def check_hire_box_free(
    conn: sqlite3.Connection,
    hire_box_id: int,
    starts: str,
    ends: str,
    *,
    exclude_booking_id: int = 0,
) -> None:
    ref = _clash(
        conn,
        "SELECT b.ref FROM transport_bookings b"
        " JOIN transport_booking_boxes x ON x.booking_id = b.id"
        f" WHERE x.hire_box_id = ? AND b.id != ? AND b.{_LIVE}"
        " AND b.starts_at < ? AND b.ends_at > ? LIMIT 1",
        (hire_box_id, exclude_booking_id, ends, starts),
    )
    if ref is not None:
        raise ConflictError("hire box already booked then", detail=ref)


def booking_horses(conn: sqlite3.Connection, booking_id: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT h.id, h.ref, h.name, h.status FROM booking_horses bh"
        " JOIN horses h ON h.id = bh.horse_id WHERE bh.booking_id = ? ORDER BY h.ref",
        (booking_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def booking_boxes(conn: sqlite3.Connection, booking_id: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT x.hire_box_id, x.daily_cents, hb.ref, hb.name, hb.capacity_horses"
        " FROM transport_booking_boxes x JOIN hire_boxes hb ON hb.id = x.hire_box_id"
        " WHERE x.booking_id = ? ORDER BY hb.ref",
        (booking_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def booking_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    vehicle = conn.execute(
        "SELECT ref, name, plate FROM vehicles WHERE id = ?", (row["vehicle_id"],)
    ).fetchone()
    owner = conn.execute(
        "SELECT ref, display_name FROM owners WHERE id = ?", (row["owner_id"],)
    ).fetchone()
    driver = None
    if row["driver_user_id"] is not None:
        user = conn.execute(
            "SELECT username, display_name, role FROM users WHERE id = ?",
            (row["driver_user_id"],),
        ).fetchone()
        driver = dict(user) if user is not None else None
    horses = booking_horses(conn, int(str(row["id"])))
    boxes = booking_boxes(conn, int(str(row["id"])))
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "vehicle_ref": str(vehicle[0]) if vehicle else None,
        "vehicle_name": str(vehicle[1]) if vehicle else None,
        "vehicle_plate": str(vehicle[2]) if vehicle else None,
        "owner_ref": str(owner[0]) if owner else None,
        "owner_name": str(owner[1]) if owner else None,
        "driver": driver,
        "external_driver": row["external_driver"],
        "starts_at": str(row["starts_at"]),
        "ends_at": str(row["ends_at"]),
        "purpose": str(row["purpose"]),
        "status": str(row["status"]),
        "base_cents": int(str(row["base_cents"])),
        "per_km_cents": int(str(row["per_km_cents"])),
        "horses": [{"ref": str(h["ref"]), "name": str(h["name"])} for h in horses],
        "hire_boxes": [
            {
                "ref": str(b["ref"]),
                "name": str(b["name"]),
                "daily_cents": int(str(b["daily_cents"])),
            }
            for b in boxes
        ],
        "cancel_reason": row["cancel_reason"],
        "cancelled_at": row["cancelled_at"],
        "fee_bp": row["fee_bp"],
        **meta(row),
    }
