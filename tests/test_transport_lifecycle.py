"""Transport lifecycle: state machine, 48h cancellation, no-show."""

from __future__ import annotations

import pytest
from transport_fixtures import START, add_leg, book, transport_setup

from hoofline import transport
from hoofline.errors import ConflictError, ValidationError
from hoofline.store import Store


def test_happy_path_states(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    assert transport.confirm_booking(yard_store, actor="jo", ref=ref)["status"] == "confirmed"
    assert transport.start_booking(yard_store, actor="jo", ref=ref)["status"] == "in_transit"
    done = transport.complete_booking(yard_store, actor="jo", ref=ref)
    assert done["status"] == "completed"
    assert done["amount_cents"] == 5000


def test_illegal_transitions_name_from_to(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    with pytest.raises(ConflictError, match="cannot move from requested to in_transit"):
        transport.start_booking(yard_store, actor="jo", ref=ref)
    with pytest.raises(ConflictError, match="cannot move from requested to completed"):
        transport.complete_booking(yard_store, actor="jo", ref=ref)
    with pytest.raises(ConflictError, match="cannot move from requested to no_show"):
        transport.no_show_booking(yard_store, actor="jo", ref=ref)
    transport.confirm_booking(yard_store, actor="jo", ref=ref)
    with pytest.raises(ConflictError, match="cannot move from confirmed to completed"):
        transport.complete_booking(yard_store, actor="jo", ref=ref)
    transport.start_booking(yard_store, actor="jo", ref=ref)
    with pytest.raises(ConflictError, match="cannot move from in_transit to cancelled"):
        transport.cancel_booking(yard_store, actor="jo", ref=ref)
    transport.complete_booking(yard_store, actor="jo", ref=ref)
    with pytest.raises(ConflictError, match="cannot move from completed to cancelled"):
        transport.cancel_booking(yard_store, actor="jo", ref=ref)


def test_cancellation_bp_boundaries() -> None:
    # Start 2027-02-01T08:00Z; exactly 48h before is still free.
    assert transport.cancellation_bp(START, "2027-01-30T08:00:00Z") == 0
    assert transport.cancellation_bp(START, "2027-01-30T07:59:59Z") == 0
    assert transport.cancellation_bp(START, "2027-01-30T08:00:01Z") == 5000
    assert transport.cancellation_bp(START, "2027-02-01T07:59:59Z") == 5000


def test_free_cancellation_at_48h(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    add_leg(yard_store, ref)
    cancelled = transport.cancel_booking(
        yard_store, actor="jo", ref=ref, at="2027-01-30T08:00:00Z",
        reason="show postponed")
    assert cancelled["status"] == "cancelled"
    assert cancelled["fee_bp"] == 0
    assert cancelled["fee_cents"] == 0
    assert cancelled["cancel_reason"] == "show postponed"
    charge = transport.show_charge(yard_store, ref)
    assert charge["code"] == "cancellation_fee"
    assert charge["bp"] == 0
    assert charge["amount_cents"] == 0
    assert charge["finalized"] is True


def test_late_cancellation_half_fee(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    add_leg(yard_store, ref)  # total 6000
    transport.confirm_booking(yard_store, actor="jo", ref=ref)
    cancelled = transport.cancel_booking(
        yard_store, actor="jo", ref=ref, at="2027-01-30T08:00:01Z")
    assert cancelled["fee_bp"] == 5000
    assert cancelled["fee_cents"] == 3000
    charge = transport.show_charge(yard_store, ref)
    assert charge["amount_cents"] == 3000
    shares = charge["shares"]
    assert isinstance(shares, list) and len(shares) == 2
    assert {share["amount_cents"] for share in shares} == {1500}


def test_no_show_full_fee(yard_store: Store) -> None:
    refs = transport_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    add_leg(yard_store, ref)
    transport.confirm_booking(yard_store, actor="jo", ref=ref)
    ended = transport.no_show_booking(
        yard_store, actor="jo", ref=ref, at=START, reason="nobody at yard")
    assert ended["status"] == "no_show"
    assert ended["fee_bp"] == 10000
    assert ended["fee_cents"] == 6000
    charge = transport.show_charge(yard_store, ref)
    assert charge["code"] == "no_show_fee"
    assert charge["amount_cents"] == 6000
