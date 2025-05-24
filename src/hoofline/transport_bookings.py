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


def _driver_id(
    conn: sqlite3.Connection, username: str | None, external: str | None
) -> tuple[int | None, str | None]:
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
        raise ConflictError("driver must be staff with role manager or instructor", detail=cleaned)
    return int(row[0]), None


def _usable_owner(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    owner = fetch_ref(conn, "owner", ref)
    if owner["status"] == "archived":
        raise ConflictError("archived owner cannot book transport", detail=str(owner["ref"]))
    return owner


def _usable_horses(conn: sqlite3.Connection, refs: list[str]) -> list[dict[str, object]]:
    if not refs:
        raise ValidationError("booking needs at least one horse")
    if len(set(refs)) != len(refs):
        raise ValidationError("duplicate horse in booking", detail=", ".join(refs))
    horses = []
    for ref in refs:
        horse = fetch_ref(conn, "horse", ref)
        if horse["status"] in ("retired", "deceased", "expected"):
            raise ConflictError(f"{horse['status']} horse cannot travel", detail=str(horse["ref"]))
        horses.append(horse)
    return horses


def _usable_boxes(conn: sqlite3.Connection, refs: list[str]) -> list[dict[str, object]]:
    if len(set(refs)) != len(refs):
        raise ValidationError("duplicate hire box in booking", detail=", ".join(refs))
    boxes = []
    for ref in refs:
        box = fetch_ref(conn, "hire box", ref)
        if box["status"] != "available":
            raise ConflictError("hire box is not available", detail=str(box["ref"]))
        boxes.append(box)
    return boxes


def _window(starts_at: str, ends_at: str) -> tuple[str, str]:
    starts = v.parse_iso_datetime(starts_at, "starts_at")
    ends = v.parse_iso_datetime(ends_at, "ends_at")
    if parse_stamp(ends, "ends_at") <= parse_stamp(starts, "starts_at"):
        raise ValidationError("ends_at must be after starts_at", detail=f"{starts}..{ends}")
    return starts, ends


def book_transport(
    store: Store,
    *,
    actor: str,
    vehicle_ref: str,
    owner_ref: str,
    starts_at: str,
    ends_at: str,
    purpose: str,
    horse_refs: list[str],
    driver_username: str | None = None,
    external_driver: str | None = None,
    hire_box_refs: list[str] | None = None,
) -> dict[str, object]:
    """Create a ``requested`` booking; see module docstring for rules."""
    who = v.require_actor(actor)
    clean_purpose = v.require_choice(purpose, "purpose", PURPOSES)
    starts, ends = _window(starts_at, ends_at)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        vehicle = fetch_ref(conn, "vehicle", vehicle_ref)
        if vehicle["status"] != "active":
            raise ConflictError("vehicle is not active", detail=str(vehicle["ref"]))
        owner = _usable_owner(conn, owner_ref)
        horses = _usable_horses(conn, horse_refs)
        boxes = _usable_boxes(conn, hire_box_refs or [])
        driver_id, external = _driver_id(conn, driver_username, external_driver)
        capacity = int(str(vehicle["capacity_horses"])) + sum(
            int(str(box["capacity_horses"])) for box in boxes
        )
        if len(horses) > capacity:
            raise ConflictError(
                "horses exceed vehicle plus hire box capacity",
                detail=f"{len(horses)} horses, capacity {capacity}",
            )
        check_vehicle_free(conn, int(str(vehicle["id"])), starts, ends)
        for horse in horses:
            check_horse_free(conn, int(str(horse["id"])), starts, ends)
        for box in boxes:
            check_hire_box_free(conn, int(str(box["id"])), starts, ends)
        ref = new_reference("TRN")
        conn.execute(
            "INSERT INTO transport_bookings (ref, vehicle_id, owner_id, driver_user_id,"
            " external_driver, starts_at, ends_at, purpose, status, base_cents,"
            " per_km_cents, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'requested', ?, ?, ?, ?, ?, ?)",
            (
                ref,
                vehicle["id"],
                owner["id"],
                driver_id,
                external,
                starts,
                ends,
                clean_purpose,
                vehicle["base_cents"],
                vehicle["per_km_cents"],
                stamp,
                who,
                stamp,
                who,
            ),
        )
        booking_id = int(
            conn.execute("SELECT id FROM transport_bookings WHERE ref = ?", (ref,)).fetchone()[0]
        )
        for horse in horses:
            conn.execute(
                "INSERT INTO booking_horses (booking_id, horse_id, added_at, added_by)"
                " VALUES (?, ?, ?, ?)",
                (booking_id, horse["id"], stamp, who),
            )
        for box in boxes:
            conn.execute(
                "INSERT INTO transport_booking_boxes"
                " (booking_id, hire_box_id, daily_cents, added_at, added_by)"
                " VALUES (?, ?, ?, ?, ?)",
                (booking_id, box["id"], box["daily_cents"], stamp, who),
            )
        audit(
            conn,
            who,
            "transport.book",
            ref,
            {
                "vehicle": str(vehicle["ref"]),
                "horses": len(horses),
                "hire_boxes": len(boxes),
                "purpose": clean_purpose,
            },
            stamp,
        )
        row = fetch_ref(conn, "transport booking", ref)
        return booking_view(conn, row)


def get_booking(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return booking_view(conn, fetch_ref(conn, "transport booking", ref))


_SORTS = {
    "ref": "b.ref",
    "starts_at": "b.starts_at",
    "ends_at": "b.ends_at",
    "status": "b.status",
    "purpose": "b.purpose",
}


def list_bookings(
    store: Store,
    *,
    page: Page,
    sort: str = "starts_at",
    status: str | None = None,
    vehicle_ref: str | None = None,
    owner_ref: str | None = None,
) -> dict[str, object]:
    """Paged bookings; exact status/vehicle/owner filters."""
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("b.status = ?")
        params.append(v.require_choice(status, "status", BOOKING_STATUSES))
    if vehicle_ref is not None:
        clauses.append("veh.ref = ?")
        params.append(v.require_text(vehicle_ref, "vehicle ref", max_length=20))
    if owner_ref is not None:
        clauses.append("own.ref = ?")
        params.append(v.require_text(owner_ref, "owner ref", max_length=20))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    from_where = (
        "transport_bookings b JOIN vehicles veh ON veh.id = b.vehicle_id"
        f" JOIN owners own ON own.id = b.owner_id{where}"
    )
    rows = paged(
        store,
        select="SELECT b.*",
        from_where=from_where,
        params=tuple(params),
        order="b.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, from_where, tuple(params))
    with store.transaction() as conn:
        items = [booking_view(conn, row) for row in rows]
    return page_of(items, count, page)


def _editable(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    row = fetch_ref(conn, "transport booking", ref)
    if row["status"] not in ("requested", "confirmed"):
        raise ConflictError(
            f"booking in {row['status']} cannot change horses or boxes",
            detail=str(row["ref"]),
        )
    return row


def _capacity(conn: sqlite3.Connection, booking: dict[str, object]) -> int:
    vehicle = conn.execute(
        "SELECT capacity_horses FROM vehicles WHERE id = ?", (booking["vehicle_id"],)
    ).fetchone()
    boxes = conn.execute(
        "SELECT COALESCE(SUM(hb.capacity_horses), 0) FROM transport_booking_boxes x"
        " JOIN hire_boxes hb ON hb.id = x.hire_box_id WHERE x.booking_id = ?",
        (booking["id"],),
    ).fetchone()
    return int(vehicle[0]) + int(boxes[0])


def add_booking_horse(store: Store, *, actor: str, ref: str, horse_ref: str) -> dict[str, object]:
    """Add one horse to a requested/confirmed booking, capacity-checked."""
    who = v.require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        booking = _editable(conn, ref)
        horse = _usable_horses(conn, [horse_ref])[0]
        present = conn.execute(
            "SELECT COUNT(*) FROM booking_horses WHERE booking_id = ?", (booking["id"],)
        ).fetchone()[0]
        if int(present) + 1 > _capacity(conn, booking):
            raise ConflictError(
                "horses exceed vehicle plus hire box capacity", detail=str(booking["ref"])
            )
        check_horse_free(
            conn,
            int(str(horse["id"])),
            str(booking["starts_at"]),
            str(booking["ends_at"]),
            exclude_booking_id=int(str(booking["id"])),
        )
        try:
            conn.execute(
                "INSERT INTO booking_horses (booking_id, horse_id, added_at, added_by)"
                " VALUES (?, ?, ?, ?)",
                (booking["id"], horse["id"], stamp, who),
            )
        except sqlite3.IntegrityError:
            raise ConflictError("horse already on booking", detail=str(horse["ref"])) from None
        audit(
            conn,
            who,
            "transport.add_horse",
            str(booking["ref"]),
            {"horse": str(horse["ref"])},
            stamp,
        )
        return booking_view(conn, fetch_ref(conn, "transport booking", ref))


def add_booking_box(store: Store, *, actor: str, ref: str, hire_box_ref: str) -> dict[str, object]:
    """Attach one hire box to a requested/confirmed booking.

    The box's daily rate snapshots onto the booking-box row, its
    capacity joins the booking's effective capacity, and its own
    half-open overlap is re-checked inside the transaction.
    """
    who = v.require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        booking = _editable(conn, ref)
        box = _usable_boxes(conn, [hire_box_ref])[0]
        check_hire_box_free(
            conn,
            int(str(box["id"])),
            str(booking["starts_at"]),
            str(booking["ends_at"]),
            exclude_booking_id=int(str(booking["id"])),
        )
        try:
            conn.execute(
                "INSERT INTO transport_booking_boxes"
                " (booking_id, hire_box_id, daily_cents, added_at, added_by)"
                " VALUES (?, ?, ?, ?, ?)",
                (booking["id"], box["id"], box["daily_cents"], stamp, who),
            )
        except sqlite3.IntegrityError:
            raise ConflictError("hire box already on booking", detail=str(box["ref"])) from None
        audit(
            conn,
            who,
            "transport.add_box",
            str(booking["ref"]),
            {"hire_box": str(box["ref"])},
            stamp,
        )
        return booking_view(conn, fetch_ref(conn, "transport booking", ref))
