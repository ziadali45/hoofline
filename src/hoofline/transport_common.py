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
from datetime import datetime, timedelta, timezone

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, require_sort
from hoofline.stock import _audit, round_half_up_div
from hoofline.store import Store
from hoofline.validation import parse_iso_datetime, require_int, require_text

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
    stamp: str,
) -> None:
    _audit(conn, actor, action, "transport", entity_id, detail, stamp)


def check_transition(
    table: dict[str, tuple[str, ...]], entity: str, current: str, target: str
) -> None:
    if target not in table.get(current, ()):
        raise ConflictError(
            f"{entity} cannot move from {current} to {target}",
            detail=f"{current} -> {target}",
        )


def stamp(at: str | None) -> str:
    from hoofline.records import utc_now_iso

    return parse_iso_datetime(at, "at") if at is not None else utc_now_iso()


def parse_stamp(value: str, field: str) -> datetime:
    return datetime.fromisoformat(parse_iso_datetime(value, field).replace("Z", "+00:00"))


def format_stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def hire_days(starts_at: str, ends_at: str) -> int:
    """Whole hire days spanned, rounding any part-day up (min 1)."""
    seconds = int((parse_stamp(ends_at, "ends_at") - parse_stamp(starts_at, "starts_at"))
                  .total_seconds())
    if seconds <= 0:
        raise ValidationError("ends_at must be after starts_at", detail=ends_at)
    return max(1, -(-seconds // 86_400))
