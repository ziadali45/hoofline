"""Transport manifest, metrics, and health invariants."""

from __future__ import annotations

from transport_fixtures import add_leg, book, make_box, transport_setup

from hoofline import transport
from hoofline.observability import health_report, metric_counters
from hoofline.store import Store


def test_manifest_contents(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    box = make_box(yard_store)
    booking = book(yard_store, refs, hire_box_refs=[box["ref"]])
    ref = str(booking["ref"])
    add_leg(yard_store, ref)
    sheet = transport.manifest(yard_store, ref)
    assert sheet["booking_ref"] == ref
    assert sheet["vehicle_plate"] == "AB123"
    assert sheet["external_driver"] == "Rita Fox"
    assert sheet["purpose"] == "show"
    horses = sheet["horses"]
    assert isinstance(horses, list) and len(horses) == 2
    assert {horse["name"] for horse in horses} == {"Amber", "Brio"}
    assert {horse["owner_name"] for horse in horses} == {"Ana Ruiz", "Ben Cole"}
    assert len(sheet["hire_boxes"]) == 1  # type: ignore[arg-type]
    assert len(sheet["legs"]) == 1  # type: ignore[arg-type]
    assert sheet["total_km_x10"] == 125
    assert sheet["total_cents"] == 5000 + 1000 + 1500
    assert sheet["finalized_cents"] == 0


def test_manifest_after_completion(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    add_leg(yard_store, ref)
    transport.confirm_booking(yard_store, actor="jo", ref=ref)
    transport.start_booking(yard_store, actor="jo", ref=ref)
    transport.complete_booking(yard_store, actor="jo", ref=ref)
    sheet = transport.manifest(yard_store, ref)
    assert sheet["status"] == "completed"
    assert sheet["finalized_cents"] == 6000


def test_metrics_counts(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    make_box(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    add_leg(yard_store, ref)
    transport.confirm_booking(yard_store, actor="jo", ref=ref)
    transport.cancel_booking(yard_store, actor="jo", ref=ref,
                             at="2027-01-31T00:00:00Z")  # inside 48h: 50%
    metrics = transport.transport_metrics(yard_store)
    assert metrics["vehicles_active"] == 1
    assert metrics["hire_boxes_available"] == 1
    assert metrics["bookings_total"] == 1
    assert metrics["bookings_by_status"] == {"cancelled": 1}
    assert metrics["horses_booked"] == 2
    assert metrics["legs_total"] == 1
    assert metrics["total_km_x10"] == 125
    assert metrics["charges_finalized_cents"] == 3000
    assert metrics["fees_finalized_cents"] == 3000
    assert metrics["overlapping_live_bookings"] == 0
    assert metrics["over_capacity_bookings"] == 0
