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
