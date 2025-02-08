"""Vehicles and hire boxes: creation, plates, lifecycle, rates."""

from __future__ import annotations

import pytest
from transport_fixtures import book, make_box, make_vehicle, transport_setup

from hoofline import transport
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_add_vehicle_normalizes_plate(yard_store: Store) -> None:
    vehicle = make_vehicle(yard_store, plate="ab 123")
    assert str(vehicle["ref"]).startswith("VEH-")
    assert vehicle["plate"] == "AB123"
    assert vehicle["status"] == "active"
    assert vehicle["capacity_horses"] == 4
    assert vehicle["base_cents"] == 5000
    assert vehicle["per_km_cents"] == 80
    assert vehicle["created_by"] == "jo"


def test_duplicate_plate_conflicts(yard_store: Store) -> None:
    make_vehicle(yard_store)
    with pytest.raises(ConflictError, match="plate already registered"):
        make_vehicle(yard_store, name="Second", plate="ab123")


def test_vehicle_validation(yard_store: Store) -> None:
    with pytest.raises(ValidationError, match="kind must be one of"):
        make_vehicle(yard_store, kind="van")
    with pytest.raises(ValidationError, match="capacity_horses is below minimum"):
        make_vehicle(yard_store, capacity_horses=0)
    with pytest.raises(ValidationError, match="capacity_horses is above maximum"):
        make_vehicle(yard_store, capacity_horses=21)
    with pytest.raises(ValidationError, match="plate must be letters and digits"):
        make_vehicle(yard_store, plate="AB-123")
    with pytest.raises(ValidationError, match="base_cents must not be negative"):
        make_vehicle(yard_store, base_cents=-1)
    with pytest.raises(ValidationError, match="actor must not be blank"):
        make_vehicle(yard_store, actor=" ")


def test_get_vehicle_missing(yard_store: Store) -> None:
    with pytest.raises(NotFoundError, match="vehicle not found"):
        transport.get_vehicle(yard_store, "VEH-NOPE00")


def test_list_vehicles_filters_and_sort(yard_store: Store) -> None:
    make_vehicle(yard_store)
    make_vehicle(yard_store, name="Small Trailer", kind="trailer",
                 plate="CD456", capacity_horses=2)
    page = transport.list_vehicles(yard_store, page=Page(limit=10), sort="name")
    assert page["total"] == 2
    assert [item["name"] for item in page["items"]] == ["Big Lorry", "Small Trailer"]  # type: ignore[union-attr]
    trailers = transport.list_vehicles(
        yard_store, page=Page(), kind="trailer", sort="-capacity_horses"
    )
    assert trailers["total"] == 1
    with pytest.raises(ValidationError, match="sort must be one of"):
        transport.list_vehicles(yard_store, page=Page(), sort="plate; DROP")


def test_vehicle_lifecycle(yard_store: Store) -> None:
    vehicle = make_vehicle(yard_store)
    ref = str(vehicle["ref"])
    moved = transport.set_vehicle_status(
        yard_store, actor="jo", ref=ref, status="maintenance")
    assert moved["status"] == "maintenance"
    back = transport.set_vehicle_status(yard_store, actor="jo", ref=ref, status="active")
    assert back["status"] == "active"
    retired = transport.set_vehicle_status(
        yard_store, actor="jo", ref=ref, status="retired")
    assert retired["status"] == "retired"
    with pytest.raises(ConflictError, match="cannot move from retired to active"):
        transport.set_vehicle_status(yard_store, actor="jo", ref=ref, status="active")
    with pytest.raises(ConflictError, match="rates are frozen"):
        transport.set_vehicle_rates(yard_store, actor="jo", ref=ref,
                                    base_cents=1, per_km_cents=1)


def test_vehicle_rates_update(yard_store: Store) -> None:
    vehicle = make_vehicle(yard_store)
    updated = transport.set_vehicle_rates(
        yard_store, actor="jo", ref=str(vehicle["ref"]),
        base_cents=6000, per_km_cents=90)
    assert updated["base_cents"] == 6000
    assert updated["per_km_cents"] == 90
    assert updated["updated_by"] == "jo"


def test_vehicle_with_live_booking_cannot_leave_active(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    vehicle_ref = str(refs["vehicle"]["ref"])  # type: ignore[index]
    with pytest.raises(ConflictError, match="live bookings"):
        transport.set_vehicle_status(yard_store, actor="jo", ref=vehicle_ref,
                                     status="maintenance")
    transport.cancel_booking(yard_store, actor="jo", ref=str(booking["ref"]),
                             at="2027-01-01T00:00:00Z")
    moved = transport.set_vehicle_status(yard_store, actor="jo", ref=vehicle_ref,
                                         status="maintenance")
    assert moved["status"] == "maintenance"
