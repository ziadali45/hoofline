"""Vehicles (migration 60): lorries and trailers that carry horses.

A vehicle is ``active``, ``maintenance``, or ``retired`` (terminal);
only active vehicles take new bookings. ``base_cents`` and
``per_km_cents`` are the current rates: bookings snapshot them, so
editing a rate here never rewrites a booked journey. Plates are
unique across the fleet, normalized to upper case without spaces.
"""

from __future__ import annotations

from hoofline.errors import ConflictError, ValidationError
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
        raise ValidationError("plate must be letters and digits", detail=cleaned)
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
    capacity = require_int(
        capacity_horses, "capacity_horses", minimum=1, maximum=MAX_VEHICLE_CAPACITY
    )
    clean_plate = _plate(plate)
    base = require_money_cents(base_cents, "base_cents")
    per_km = require_money_cents(per_km_cents, "per_km_cents")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        clash = conn.execute("SELECT ref FROM vehicles WHERE plate = ?", (clean_plate,)).fetchone()
        if clash is not None:
            raise ConflictError("plate already registered", detail=str(clash[0]))
        ref = new_reference("VEH")
        conn.execute(
            "INSERT INTO vehicles (ref, name, kind, capacity_horses, plate, status,"
            " base_cents, per_km_cents, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)",
            (
                ref,
                clean_name,
                clean_kind,
                capacity,
                clean_plate,
                base,
                per_km,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        audit(
            conn,
            who,
            "vehicle.add",
            ref,
            {"plate": clean_plate, "kind": clean_kind, "capacity_horses": capacity},
            stamp,
        )
        row = fetch_ref(conn, "vehicle", ref)
    return vehicle_view(row)


def get_vehicle(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return vehicle_view(fetch_ref(conn, "vehicle", ref))


_SORTS = {
    "ref": "ref",
    "name": "name",
    "status": "status",
    "plate": "plate",
    "capacity_horses": "capacity_horses",
}


def list_vehicles(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    status: str | None = None,
    kind: str | None = None,
) -> dict[str, object]:
    """Paged vehicles; exact status/kind filters, allow-list sort."""
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", VEHICLE_STATUSES))
    if kind is not None:
        clauses.append("kind = ?")
        params.append(require_choice(kind, "kind", VEHICLE_KINDS))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = paged(
        store,
        select="SELECT *",
        from_where=f"vehicles{where}",
        params=tuple(params),
        order="id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, f"vehicles{where}", tuple(params))
    return page_of([vehicle_view(r) for r in rows], count, page)


def set_vehicle_status(store: Store, *, actor: str, ref: str, status: str) -> dict[str, object]:
    """Move active/maintenance/retired; retiring is terminal.

    A vehicle with live future bookings cannot leave ``active``:
    the bookings would strand horses, so cancel or complete them
    first. Past completed bookings never block a status change.
    """
    who = require_actor(actor)
    target = require_choice(status, "status", VEHICLE_STATUSES)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "vehicle", ref)
        check_transition(VEHICLE_TRANSITIONS, "vehicle", str(row["status"]), target)
        if target != "active":
            live = conn.execute(
                "SELECT ref FROM transport_bookings WHERE vehicle_id = ?"
                " AND status IN ('requested', 'confirmed', 'in_transit')"
                " AND ends_at > ? ORDER BY starts_at LIMIT 1",
                (row["id"], stamp),
            ).fetchone()
            if live is not None:
                raise ConflictError("vehicle has live bookings", detail=str(live[0]))
        conn.execute(
            "UPDATE vehicles SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (target, stamp, who, row["id"]),
        )
        audit(conn, who, f"vehicle.{target}", str(row["ref"]), {}, stamp)
        updated = fetch_ref(conn, "vehicle", str(row["ref"]))
    return vehicle_view(updated)


def set_vehicle_rates(
    store: Store, *, actor: str, ref: str, base_cents: int, per_km_cents: int
) -> dict[str, object]:
    """Update current rates; booked journeys keep their snapshot."""
    who = require_actor(actor)
    base = require_money_cents(base_cents, "base_cents")
    per_km = require_money_cents(per_km_cents, "per_km_cents")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "vehicle", ref)
        if row["status"] == "retired":
            raise ConflictError("retired vehicle rates are frozen", detail=str(row["ref"]))
        conn.execute(
            "UPDATE vehicles SET base_cents = ?, per_km_cents = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (base, per_km, stamp, who, row["id"]),
        )
        audit(
            conn,
            who,
            "vehicle.rates",
            str(row["ref"]),
            {"base_cents": base, "per_km_cents": per_km},
            stamp,
        )
        updated = fetch_ref(conn, "vehicle", str(row["ref"]))
    return vehicle_view(updated)
