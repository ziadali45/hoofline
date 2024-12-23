"""Vehicles (migration 60): lorries and trailers that carry horses.

A vehicle is ``active``, ``maintenance``, or ``retired`` (terminal);
only active vehicles take new bookings. ``base_cents`` and
``per_km_cents`` are the current rates: bookings snapshot them, so
editing a rate here never rewrites a booked journey. Plates are
unique across the fleet, normalized to upper case without spaces.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.lesson_common import paged, total
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.store import Store
from hoofline.transport_common import (
    MAX_VEHICLE_CAPACITY,
    VEHICLE_KINDS,
    VEHICLE_STATUSES,
    VEHICLE_TRANSITIONS,
    audit,
    check_transition,
    fetch_ref,
    vehicle_view,
)
from hoofline.validation import (
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)


def _plate(value: str) -> str:
    cleaned = require_text(value, "plate", max_length=20).upper().replace(" ", "")
    if not cleaned.isalnum():
        raise ConflictError("plate must be letters and digits", detail=cleaned)
    return cleaned


def add_vehicle(
    store: Store,
    *,
    actor: str,
    name: str,
    kind: str,
    capacity_horses: int,
    plate: str,
    base_cents: int,
    per_km_cents: int,
) -> dict[str, object]:
    """Create an active vehicle with a fresh ``VEH-`` reference."""
    who = require_actor(actor)
    clean_name = require_text(name, "name", max_length=120)
    clean_kind = require_choice(kind, "kind", VEHICLE_KINDS)
    capacity = require_int(capacity_horses, "capacity_horses",
                           minimum=1, maximum=MAX_VEHICLE_CAPACITY)
    clean_plate = _plate(plate)
    base = require_money_cents(base_cents, "base_cents")
    per_km = require_money_cents(per_km_cents, "per_km_cents")
    stamp = utc_now_iso()
