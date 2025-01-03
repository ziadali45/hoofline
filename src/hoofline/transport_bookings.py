"""Transport bookings (migration 61): book, show, list, add horse/box.

Booking runs in one ``BEGIN IMMEDIATE`` transaction that re-checks
vehicle, horse, and hire-box overlap (half-open), effective
capacity (vehicle plus attached hire boxes), and driver eligibility
before inserting, so concurrent bookings cannot double-book a
vehicle or oversell its stalls. The driver is either a yard user
with role ``manager`` or ``instructor`` or a named external driver;
exactly one of the two, enforced in the service and by CHECK.
Rates snapshot from the vehicle and each hire box at booking time.
"""

from __future__ import annotations

import sqlite3

from hoofline import validation as v
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import paged, total
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.store import Store
from hoofline.transport_common import (
    BOOKING_STATUSES,
    DRIVER_ROLES,
    PURPOSES,
    audit,
    booking_view,
    check_hire_box_free,
    check_horse_free,
    check_vehicle_free,
    fetch_ref,
    parse_stamp,
)


def _driver_id(conn: sqlite3.Connection, username: str | None,
               external: str | None) -> tuple[int | None, str | None]:
    if (username is None) == (external is None):
        raise ValidationError("exactly one of driver user or external driver is required")
    if external is not None:
        return None, v.require_text(external, "external_driver", max_length=120)
    assert username is not None
    cleaned = v.require_text(username, "driver", max_length=120)
    row = conn.execute(
        "SELECT id, role, is_active FROM users WHERE username = ?", (cleaned,)
    ).fetchone()
    if row is None:
        raise NotFoundError("driver user not found", detail=cleaned)
    if not int(row[2]):
        raise ConflictError("driver user is inactive", detail=cleaned)
    if str(row[1]) not in DRIVER_ROLES:
        raise ConflictError(
            "driver must be staff with role manager or instructor", detail=cleaned
        )
    return int(row[0]), None
