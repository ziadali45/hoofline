"""Transport bookings: capacity, overlap, driver, snapshots."""

from __future__ import annotations

import pytest
from conftest import make_horse, make_owner
from transport_fixtures import END, START, book, make_box, seed_driver, transport_setup

from hoofline import transport
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_book_happy_path(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    assert str(booking["ref"]).startswith("TRN-")
    assert booking["status"] == "requested"
    assert booking["purpose"] == "show"
    assert booking["vehicle_plate"] == "AB123"
    assert booking["external_driver"] == "Rita Fox"
    assert booking["driver"] is None
    assert booking["base_cents"] == 5000
    assert booking["per_km_cents"] == 80
    assert len(booking["horses"]) == 2  # type: ignore[arg-type]
    assert booking["hire_boxes"] == []


def test_book_with_staff_driver(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs, external_driver=None, driver_username="mia")
    driver = booking["driver"]
    assert isinstance(driver, dict)
    assert driver["username"] == "mia"
    assert driver["role"] == "manager"
    assert booking["external_driver"] is None


def test_driver_rules(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    with pytest.raises(ValidationError, match="exactly one of driver"):
        book(yard_store, refs, driver_username="mia")  # both set
    with pytest.raises(ValidationError, match="exactly one of driver"):
        book(yard_store, refs, external_driver=None)  # neither set
    with pytest.raises(NotFoundError, match="driver user not found"):
        book(yard_store, refs, external_driver=None, driver_username="ghost")
    seed_driver(yard_store, "sam", role="staff")
    with pytest.raises(ConflictError, match="role manager or instructor"):
        book(yard_store, refs, external_driver=None, driver_username="sam")
    seed_driver(yard_store, "ivy", role="instructor")
    booking = book(yard_store, refs, external_driver=None, driver_username="ivy")
    assert booking["driver"]["role"] == "instructor"  # type: ignore[index]


def test_capacity_enforced(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    extra = [make_horse(yard_store, name) for name in ("Clover", "Dune", "Elm")]
    horse_refs = [refs["horse_a"]["ref"], refs["horse_b"]["ref"]]  # type: ignore[index]
    horse_refs += [str(horse["ref"]) for horse in extra]
    with pytest.raises(ConflictError, match="exceed vehicle plus hire box capacity"):
        book(yard_store, refs, horse_refs=horse_refs)  # 5 horses, capacity 4


def test_hire_box_extends_capacity(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    box = make_box(yard_store)  # +2 stalls
    extra = [make_horse(yard_store, name) for name in ("Clover", "Dune", "Elm", "Fern")]
    horse_refs = [refs["horse_a"]["ref"], refs["horse_b"]["ref"]]  # type: ignore[index]
    horse_refs += [str(horse["ref"]) for horse in extra]
    booking = book(yard_store, refs, horse_refs=horse_refs,
                   hire_box_refs=[box["ref"]])
    assert len(booking["horses"]) == 6  # type: ignore[arg-type]
    assert booking["hire_boxes"][0]["daily_cents"] == 1500  # type: ignore[index]


def test_vehicle_overlap_half_open(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    book(yard_store, refs)
    other = make_horse(yard_store, "Clover")
    with pytest.raises(ConflictError, match="vehicle already booked"):
        book(yard_store, refs, horse_refs=[other["ref"]],
             starts_at="2027-02-01T17:00:00Z", ends_at="2027-02-01T20:00:00Z")
    # Touching endpoint [08:00, 18:00) then [18:00, 20:00) is fine.
    later = book(yard_store, refs, horse_refs=[other["ref"]],
                 starts_at=END, ends_at="2027-02-01T20:00:00Z")
    assert later["status"] == "requested"


def test_horse_overlap(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    book(yard_store, refs)
    from transport_fixtures import make_vehicle

    second = make_vehicle(yard_store, name="Trailer", kind="trailer", plate="ZZ999")
    with pytest.raises(ConflictError, match="horse already travelling"):
        book(yard_store, refs, vehicle_ref=second["ref"],
             horse_refs=[refs["horse_a"]["ref"]])  # type: ignore[index]


def test_hire_box_overlap(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    box = make_box(yard_store)
    book(yard_store, refs, hire_box_refs=[box["ref"]])
    other = make_horse(yard_store, "Clover")
    from transport_fixtures import make_vehicle

    second = make_vehicle(yard_store, name="Trailer", kind="trailer", plate="ZZ999")
    with pytest.raises(ConflictError, match="hire box already booked"):
        book(yard_store, refs, vehicle_ref=second["ref"],
             horse_refs=[other["ref"]], hire_box_refs=[box["ref"]])


def test_booking_validation(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    with pytest.raises(ValidationError, match="purpose must be one of"):
        book(yard_store, refs, purpose="party")
    with pytest.raises(ValidationError, match="ends_at must be after starts_at"):
        book(yard_store, refs, ends_at=START)
    with pytest.raises(ValidationError, match="at least one horse"):
        book(yard_store, refs, horse_refs=[])
    with pytest.raises(ValidationError, match="duplicate horse"):
        ref = refs["horse_a"]["ref"]  # type: ignore[index]
        book(yard_store, refs, horse_refs=[ref, ref])
    with pytest.raises(NotFoundError, match="vehicle not found"):
        book(yard_store, refs, vehicle_ref="VEH-NOPE00")
    with pytest.raises(NotFoundError, match="horse not found"):
        book(yard_store, refs, horse_refs=["HRS-NOPE00"])


def test_unusable_parties(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    retired = make_horse(yard_store, "Old Tom", status="retired")
    with pytest.raises(ConflictError, match="retired horse cannot travel"):
        book(yard_store, refs, horse_refs=[retired["ref"]])
    archived = make_owner(yard_store, "Gone", status="archived")
    with pytest.raises(ConflictError, match="archived owner"):
        book(yard_store, refs, owner_ref=archived["ref"])
    vehicle_ref = str(refs["vehicle"]["ref"])  # type: ignore[index]
    transport.set_vehicle_status(yard_store, actor="jo", ref=vehicle_ref,
                                 status="maintenance")
    with pytest.raises(ConflictError, match="vehicle is not active"):
        book(yard_store, refs)
    box = make_box(yard_store)
    transport.set_hire_box_status(yard_store, actor="jo", ref=str(box["ref"]),
                                  status="maintenance")
    transport.set_vehicle_status(yard_store, actor="jo", ref=vehicle_ref, status="active")
    with pytest.raises(ConflictError, match="hire box is not available"):
        book(yard_store, refs, hire_box_refs=[box["ref"]])
