"""Transport charges: mileage x10, split remainder, hire rent."""

from __future__ import annotations

import pytest
from tests.conftest import make_horse, make_owner
from tests.transport_fixtures import add_leg, book, make_box, own_horse, transport_setup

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


def test_charge_preview_base_plus_mileage(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    add_leg(yard_store, ref)  # 12.5 km
    add_leg(
        yard_store,
        ref,
        from_place="Showground",
        to_place="Yard",
        distance_km_x10=125,
        depart_at="2027-02-01T16:00:00Z",
        arrive_at="2027-02-01T17:30:00Z",
    )
    charge = transport.show_charge(yard_store, ref)
    assert charge["base_cents"] == 5000
    assert charge["total_km_x10"] == 250
    assert charge["mileage_cents"] == 2000  # 25.0 km * 80
    assert charge["hire_cents"] == 0
    assert charge["total_cents"] == 7000
    assert charge["finalized"] is False
    assert charge["code"] == "share"
    shares = charge["shares"]
    assert isinstance(shares, list) and len(shares) == 2
    assert sum(int(share["amount_cents"]) for share in shares) == 7000
    assert {share["amount_cents"] for share in shares} == {3500}


def test_charge_includes_hire_box_rent(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    box = make_box(yard_store)  # 1500/day
    booking = book(
        yard_store, refs, hire_box_refs=[box["ref"]], ends_at="2027-02-03T09:00:00Z"
    )  # 2 days + 1h -> 3 hire days
    charge = transport.show_charge(yard_store, str(booking["ref"]))
    assert charge["hire_days"] == 3
    assert charge["hire_cents"] == 4500
    assert charge["total_cents"] == 5000 + 4500


def test_split_remainder_across_three_owners(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    owner_c = make_owner(yard_store, "Cleo Hart")
    horse_c = make_horse(yard_store, "Clover")
    own_horse(yard_store, str(horse_c["ref"]), int(str(owner_c["id"])))
    booking = book(
        yard_store,
        refs,
        horse_refs=[
            refs["horse_a"]["ref"],
            refs["horse_b"]["ref"],  # type: ignore[index]
            horse_c["ref"],
        ],
    )
    charge = transport.show_charge(yard_store, str(booking["ref"]))
    assert charge["total_cents"] == 5000  # no legs yet
    shares = charge["shares"]
    assert isinstance(shares, list) and len(shares) == 3
    amounts = sorted(int(share["amount_cents"]) for share in shares)
    assert amounts == [1666, 1666, 1668]  # remainder 2 to first by ref
    first_ref = min(str(share["owner_ref"]) for share in shares)
    first = next(share for share in shares if share["owner_ref"] == first_ref)
    assert first["amount_cents"] == 1668


def test_same_owner_two_horses_one_share(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    # Both horses primary-owned by owner A: one share, full total.
    own_horse(
        yard_store,
        str(refs["horse_b"]["ref"]),  # type: ignore[index]
        int(str(refs["owner_a"]["id"])),
    )  # type: ignore[index]
    booking = book(yard_store, refs)
    charge = transport.show_charge(yard_store, str(booking["ref"]))
    shares = charge["shares"]
    assert isinstance(shares, list) and len(shares) == 1
    assert shares[0]["amount_cents"] == 5000
    assert shares[0]["owner_ref"] == refs["owner_a"]["ref"]  # type: ignore[index]


def test_horse_without_primary_falls_back_to_booking_owner(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    stray = make_horse(yard_store, "Stray")  # no ownership shares
    booking = book(yard_store, refs, horse_refs=[stray["ref"]])
    charge = transport.show_charge(yard_store, str(booking["ref"]))
    shares = charge["shares"]
    assert isinstance(shares, list) and len(shares) == 1
    assert shares[0]["owner_ref"] == refs["owner_a"]["ref"]  # type: ignore[index]


def test_completed_charge_finalizes_and_freezes(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    add_leg(yard_store, ref)
    transport.confirm_booking(yard_store, actor="jo", ref=ref)
    transport.start_booking(yard_store, actor="jo", ref=ref)
    done = transport.complete_booking(yard_store, actor="jo", ref=ref)
    assert done["amount_cents"] == 6000  # 5000 base + 1000 mileage
    charge = transport.show_charge(yard_store, ref)
    assert charge["finalized"] is True
    assert charge["amount_cents"] == 6000
    assert charge["bp"] is None
    shares = charge["shares"]
    assert isinstance(shares, list)
    assert sum(int(share["amount_cents"]) for share in shares) == 6000
    # Rate changes after completion never rewrite the stored rows.
    transport.set_vehicle_rates(
        yard_store,
        actor="jo",
        ref=str(refs["vehicle"]["ref"]),  # type: ignore[index]
        base_cents=1,
        per_km_cents=1,
    )
    again = transport.show_charge(yard_store, ref)
    assert again["amount_cents"] == 6000
