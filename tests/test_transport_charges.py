"""Transport charges: mileage x10, split remainder, hire rent."""

from __future__ import annotations

import pytest
from conftest import make_horse, make_owner
from transport_fixtures import add_leg, book, make_box, own_horse, transport_setup

from hoofline import transport
from hoofline.errors import ValidationError
from hoofline.store import Store


def test_mileage_arithmetic_x10() -> None:
    # 12.5 km at 80 cents/km = 1000 cents exactly.
    assert transport.mileage_cents(80, 125) == 1000
    # 0.1 km at 85 cents/km = 8.5 cents, half-up to 9.
    assert transport.mileage_cents(85, 1) == 9
    # 0.1 km at 84 cents/km = 8.4 cents, down to 8.
    assert transport.mileage_cents(84, 1) == 8
    assert transport.mileage_cents(80, 0) == 0
    assert transport.mileage_cents(0, 125) == 0
    with pytest.raises(ValidationError):
        transport.mileage_cents(-1, 125)


def test_bp_share_half_up() -> None:
    assert transport.bp_share_cents(6000, 5000) == 3000
    assert transport.bp_share_cents(6001, 5000) == 3001  # 3000.5 up
    assert transport.bp_share_cents(6000, 10000) == 6000
    assert transport.bp_share_cents(6000, 0) == 0


def test_split_remainder_to_first_by_ref() -> None:
    shares = transport.split_cents(100, ["OWN-BBBBBB", "OWN-AAAAAA", "OWN-CCCCCC"])
    assert shares == [("OWN-AAAAAA", 34), ("OWN-BBBBBB", 33), ("OWN-CCCCCC", 33)]
    assert sum(cents for _ref, cents in shares) == 100
    assert transport.split_cents(101, ["OWN-AAAAAA", "OWN-AAAAAA"]) == [("OWN-AAAAAA", 101)]
    with pytest.raises(ValidationError, match="at least one owner"):
        transport.split_cents(100, [])


def test_hire_days_rounds_part_day_up() -> None:
    assert transport.hire_days("2027-02-01T08:00:00Z", "2027-02-01T18:00:00Z") == 1
    assert transport.hire_days("2027-02-01T08:00:00Z", "2027-02-02T08:00:00Z") == 1
    assert transport.hire_days("2027-02-01T08:00:00Z", "2027-02-02T08:00:01Z") == 2
    assert transport.hire_days("2027-02-01T08:00:00Z", "2027-02-04T09:00:00Z") == 4
