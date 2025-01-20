"""Transport manifest, metrics, and health invariants.

The manifest is the driver's sheet for one booking: vehicle, plate,
driver, window, horses with their primary owners, hire boxes, legs,
total distance, and the charge summary. Metrics feed the top-level
health report; overlapping live bookings on one vehicle or horses
over effective capacity are invariant violations (health error),
mirroring the lesson invariants.
"""

from __future__ import annotations

from hoofline.lesson_common import total
from hoofline.store import Store
from hoofline.transport_charges import charge_components, stored_charges
from hoofline.transport_common import booking_view, fetch_ref
from hoofline.transport_legs import list_legs


def manifest(store: Store, ref: str) -> dict[str, object]:
    """Driver's sheet for one booking; see module docstring."""
    with store.transaction() as conn:
        booking = fetch_ref(conn, "transport booking", ref)
        view = booking_view(conn, booking)
        legs = list_legs(conn, int(str(booking["id"])))
        components = charge_components(conn, booking)
        horses = conn.execute(
            "SELECT h.ref, h.name, o.ref AS owner_ref, o.display_name AS owner_name"
            " FROM booking_horses bh JOIN horses h ON h.id = bh.horse_id"
            " LEFT JOIN horse_owners ho ON ho.horse_id = h.id AND ho.is_primary = 1"
            " LEFT JOIN owners o ON o.id = ho.owner_id"
            " WHERE bh.booking_id = ? ORDER BY h.ref",
            (booking["id"],),
        ).fetchall()
        stored = stored_charges(conn, int(str(booking["id"])))
    return {
        "booking_ref": view["ref"],
        "status": view["status"],
        "purpose": view["purpose"],
        "starts_at": view["starts_at"],
        "ends_at": view["ends_at"],
        "vehicle_ref": view["vehicle_ref"],
        "vehicle_name": view["vehicle_name"],
        "vehicle_plate": view["vehicle_plate"],
        "driver": view["driver"],
        "external_driver": view["external_driver"],
        "owner_ref": view["owner_ref"],
        "horses": [dict(row) for row in horses],
        "hire_boxes": view["hire_boxes"],
        "legs": legs,
        "total_km_x10": components["total_km_x10"],
        "total_cents": components["total_cents"],
        "finalized_cents": sum(int(str(row["amount_cents"])) for row in stored),
    }
