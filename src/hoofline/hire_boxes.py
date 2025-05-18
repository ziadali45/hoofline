"""Travelling hire boxes (migration 62).

A hire box is a portable stall unit rented by the day and attached
to a transport booking; its capacity adds to the vehicle's for that
journey and its ``daily_cents`` snapshots onto the booking-box row
at attach time. Status is ``available``, ``maintenance``, or
``retired`` (terminal); only available boxes attach to new
bookings, and a box with live bookings cannot leave ``available``.
"""

from __future__ import annotations

from hoofline import validation as v
from hoofline.errors import ConflictError
from hoofline.lesson_common import paged, total
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.store import Store
from hoofline.transport_common import (
    HIRE_BOX_STATUSES,
    HIRE_BOX_TRANSITIONS,
    MAX_HIRE_BOX_CAPACITY,
    audit,
    check_transition,
    fetch_ref,
    hire_box_view,
)


def add_hire_box(
    store: Store, *, actor: str, name: str, capacity_horses: int, daily_cents: int
) -> dict[str, object]:
    """Create an available hire box with a fresh ``HBX-`` reference."""
    who = v.require_actor(actor)
    clean_name = v.require_text(name, "name", max_length=120)
    capacity = v.require_int(
        capacity_horses, "capacity_horses", minimum=1, maximum=MAX_HIRE_BOX_CAPACITY
    )
    daily = v.require_money_cents(daily_cents, "daily_cents")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        clash = conn.execute("SELECT ref FROM hire_boxes WHERE name = ?", (clean_name,)).fetchone()
        if clash is not None:
            raise ConflictError("hire box name already used", detail=str(clash[0]))
        ref = new_reference("HBX")
        conn.execute(
            "INSERT INTO hire_boxes (ref, name, capacity_horses, daily_cents, status,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, 'available', ?, ?, ?, ?)",
            (ref, clean_name, capacity, daily, stamp, who, stamp, who),
        )
        audit(
            conn, who, "hire_box.add", ref, {"name": clean_name, "capacity_horses": capacity}, stamp
        )
        row = fetch_ref(conn, "hire box", ref)
    return hire_box_view(row)


def get_hire_box(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return hire_box_view(fetch_ref(conn, "hire box", ref))


_SORTS = {
    "ref": "ref",
    "name": "name",
    "status": "status",
    "daily_cents": "daily_cents",
    "capacity_horses": "capacity_horses",
}


def list_hire_boxes(
    store: Store, *, page: Page, sort: str = "name", status: str | None = None
) -> dict[str, object]:
    """Paged hire boxes; optional exact status filter, allow-list sort."""
    where = ""
    params: tuple[object, ...] = ()
    if status is not None:
        where = " WHERE status = ?"
        params = (v.require_choice(status, "status", HIRE_BOX_STATUSES),)
    rows = paged(
        store,
        select="SELECT *",
        from_where=f"hire_boxes{where}",
        params=params,
        order="id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, f"hire_boxes{where}", params)
    return page_of([hire_box_view(r) for r in rows], count, page)


def set_hire_box_status(store: Store, *, actor: str, ref: str, status: str) -> dict[str, object]:
    """Move available/maintenance/retired; retiring is terminal.

    A box attached to a live future booking cannot leave
    ``available``; cancel or complete that booking first.
    """
    who = v.require_actor(actor)
    target = v.require_choice(status, "status", HIRE_BOX_STATUSES)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "hire box", ref)
        check_transition(HIRE_BOX_TRANSITIONS, "hire box", str(row["status"]), target)
        if target != "available":
            live = conn.execute(
                "SELECT b.ref FROM transport_bookings b"
                " JOIN transport_booking_boxes x ON x.booking_id = b.id"
                " WHERE x.hire_box_id = ?"
                " AND b.status IN ('requested', 'confirmed', 'in_transit')"
                " AND b.ends_at > ? ORDER BY b.starts_at LIMIT 1",
                (row["id"], stamp),
            ).fetchone()
            if live is not None:
                raise ConflictError("hire box has live bookings", detail=str(live[0]))
        conn.execute(
            "UPDATE hire_boxes SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (target, stamp, who, row["id"]),
        )
        audit(conn, who, f"hire_box.{target}", str(row["ref"]), {}, stamp)
        updated = fetch_ref(conn, "hire box", str(row["ref"]))
    return hire_box_view(updated)


def set_hire_box_rate(store: Store, *, actor: str, ref: str, daily_cents: int) -> dict[str, object]:
    """Update the daily rate; attached bookings keep their snapshot."""
    who = v.require_actor(actor)
    daily = v.require_money_cents(daily_cents, "daily_cents")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "hire box", ref)
        if row["status"] == "retired":
            raise ConflictError("retired hire box rate is frozen", detail=str(row["ref"]))
        conn.execute(
            "UPDATE hire_boxes SET daily_cents = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (daily, stamp, who, row["id"]),
        )
        audit(conn, who, "hire_box.rate", str(row["ref"]), {"daily_cents": daily}, stamp)
        updated = fetch_ref(conn, "hire box", str(row["ref"]))
    return hire_box_view(updated)
