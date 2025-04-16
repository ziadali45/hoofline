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


def _sum(store: Store, sql: str) -> int:
    row = store.query_one(sql)
    return int(str(row["n"])) if row and row["n"] is not None else 0


_LIVE = "status IN ('requested', 'confirmed', 'in_transit', 'completed')"


def transport_metrics(store: Store) -> dict[str, object]:
    """Aggregate transport counters for health/metrics reporting."""
    by_status = {
        str(row["status"]): int(str(row["n"]))
        for row in store.query(
            "SELECT status, COUNT(*) AS n FROM transport_bookings GROUP BY status"
        )
    }
    return {
        "vehicles_active": total(store, "vehicles WHERE status = 'active'"),
        "vehicles_total": total(store, "vehicles"),
        "hire_boxes_available": total(store, "hire_boxes WHERE status = 'available'"),
        "hire_boxes_total": total(store, "hire_boxes"),
        "bookings_total": total(store, "transport_bookings"),
        "bookings_by_status": by_status,
        "horses_booked": total(store, "booking_horses"),
        "legs_total": total(store, "journey_legs"),
        "total_km_x10": _sum(store, "SELECT SUM(distance_km_x10) AS n FROM journey_legs"),
        "charges_finalized_cents": _sum(
            store, "SELECT SUM(amount_cents) AS n FROM transport_charges"
        ),
        "fees_finalized_cents": _sum(
            store,
            "SELECT SUM(amount_cents) AS n FROM transport_charges"
            " WHERE code IN ('cancellation_fee', 'no_show_fee')",
        ),
        "overlapping_live_bookings": _sum(
            store,
            "SELECT COUNT(*) AS n FROM transport_bookings a"
            " JOIN transport_bookings b ON a.id < b.id"
            " AND a.vehicle_id = b.vehicle_id"
            f" AND a.{_LIVE} AND b.{_LIVE}"
            " AND a.starts_at < b.ends_at AND b.starts_at < a.ends_at",
        ),
        "over_capacity_bookings": _sum(
            store,
            "SELECT COUNT(*) AS n FROM transport_bookings b"
            " JOIN vehicles veh ON veh.id = b.vehicle_id"
            " WHERE (SELECT COUNT(*) FROM booking_horses bh WHERE bh.booking_id = b.id)"
            " > veh.capacity_horses + COALESCE(("
            " SELECT SUM(hb.capacity_horses) FROM transport_booking_boxes x"
            " JOIN hire_boxes hb ON hb.id = x.hire_box_id"
            " WHERE x.booking_id = b.id), 0)",
        ),
    }


def transport_tables_present(store: Store) -> bool:
    row = store.query_one(
        "SELECT COUNT(*) AS n FROM sqlite_master"
        " WHERE type = 'table' AND name = 'transport_bookings'"
    )
    return bool(row and int(str(row["n"])))


def transport_health(store: Store) -> dict[str, object]:
    """Invariant status/detail for the top-level health report."""
    if not transport_tables_present(store):
        return {"status": "error", "detail": "transport tables not migrated; run init"}
    metrics = transport_metrics(store)
    broken = int(str(metrics["overlapping_live_bookings"])) + int(
        str(metrics["over_capacity_bookings"])
    )
    if broken:
        return {"status": "error", "detail": f"{broken} transport invariant violations"}
    return {
        "status": "ok",
        "detail": (
            f"{metrics['vehicles_active']} active vehicles, "
            f"{metrics['bookings_total']} bookings, "
            f"{metrics['total_km_x10']} km x10 driven"
        ),
    }
