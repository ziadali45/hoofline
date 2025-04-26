"""Arena bookings (migration 51): fees, overlap, capacity, holds."""

from __future__ import annotations

import pytest

from conftest import arena_setup, make_owner
from hoofline import arena
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.owners import transition_owner
from hoofline.records import Page
from hoofline.store import Store

AT = "2027-01-01T08:00:00Z"


def book(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "arena_ref": refs["arena"],
        "owner_ref": refs["owner"],
        "starts_at": "2027-01-10T10:00:00Z",
        "ends_at": "2027-01-10T11:30:00Z",
        "purpose": "schooling",
        "riders_count": 2,
        "at": AT,
    }
    args.update(over)
    return arena.book_arena(store, **args)  # type: ignore[arg-type]


def test_book_held_fee_tax_and_hold_expiry(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    booking = book(yard_store, refs)
    assert str(booking["ref"]).startswith("ABK-")
    assert booking["status"] == "held"
    assert booking["duration_min"] == 90
    # 2000 cents/hour * 90/60 = 3000; tax 1000bp = 300.
    assert booking["fee_cents"] == 3000
    assert booking["tax_cents"] == 300
    assert booking["total_cents"] == 3300
    assert booking["hold_expires_at"] == "2027-01-03T08:00:00Z"
    assert booking["capacity_warning"] is False


def test_fee_rounding_half_up(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    arena.set_arena_rate(
        yard_store,
        actor="jo",
        arena_ref=refs["arena"],
        purpose="schooling",
        hourly_cents=1001,
        tax_bp=333,
    )
    booking = book(
        yard_store,
        refs,
        starts_at="2027-01-10T10:00:00Z",
        ends_at="2027-01-10T10:30:00Z",
    )
    # 1001 * 30/60 = 500.5 -> 501; tax 501*333/10000 = 16.68 -> 17.
    assert booking["fee_cents"] == 501
    assert booking["tax_cents"] == 17
    assert booking["total_cents"] == 518


def test_rate_change_does_not_rewrite_booking(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    booking = book(yard_store, refs, confirm=True)
    arena.set_arena_rate(
        yard_store,
        actor="jo",
        arena_ref=refs["arena"],
        purpose="schooling",
        hourly_cents=9999,
        tax_bp=0,
    )
    again = arena.get_booking(yard_store, str(booking["ref"]))
    assert again["hourly_cents"] == 2000
    assert again["fee_cents"] == 3000
    assert again["status"] == "confirmed"
    assert again["hold_expires_at"] is None


def test_overlap_half_open_and_cancel_frees(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    first = book(yard_store, refs)
    with pytest.raises(ConflictError) as exc:
        book(yard_store, refs, starts_at="2027-01-10T11:00:00Z", ends_at="2027-01-10T12:00:00Z")
    assert str(first["ref"]) in str(exc.value.detail)
    touching = book(
        yard_store,
        refs,
        starts_at="2027-01-10T11:30:00Z",
        ends_at="2027-01-10T12:30:00Z",
    )
    assert touching["status"] == "held"
    arena.cancel_booking(yard_store, actor="jo", ref=str(first["ref"]), reason="rain")
    rebooked = book(yard_store, refs)
    assert rebooked["starts_at"] == "2027-01-10T10:00:00Z"


def test_capacity_advisory_schooling_hard_clinic_event(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    schooling = book(yard_store, refs, riders_count=9)
    assert schooling["capacity_warning"] is True
    assert schooling["capacity_horses"] == 4
    for purpose in ("clinic", "event", "lesson"):
        with pytest.raises(ConflictError):
            book(
                yard_store,
                refs,
                purpose=purpose,
                riders_count=5,
                starts_at="2027-01-11T10:00:00Z",
                ends_at="2027-01-11T11:00:00Z",
            )
    at_cap = book(
        yard_store,
        refs,
        purpose="clinic",
        riders_count=4,
        starts_at="2027-01-11T10:00:00Z",
        ends_at="2027-01-11T11:00:00Z",
    )
    assert at_cap["capacity_warning"] is False


def test_booking_validation_and_missing_rate(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    with pytest.raises(ValidationError):
        book(yard_store, refs, ends_at="2027-01-10T10:00:00Z")
    with pytest.raises(ValidationError):
        book(yard_store, refs, ends_at="2027-01-10T10:10:00Z")
    with pytest.raises(ValidationError):
        book(yard_store, refs, ends_at="2027-01-10T10:30:30Z")
    with pytest.raises(ValidationError):
        book(yard_store, refs, purpose="party")
    with pytest.raises(ValidationError):
        book(yard_store, refs, riders_count=0)
    with pytest.raises(ValidationError):
        book(yard_store, refs, actor=" ")
    bare = arena.add_arena(
        yard_store,
        actor="jo",
        name="Bare",
        surface="grass",
        indoor=False,
        capacity_horses=6,
    )
    with pytest.raises(NotFoundError):
        book(yard_store, refs, arena_ref=str(bare["ref"]))
    with pytest.raises(NotFoundError):
        book(yard_store, refs, owner_ref="OWN-NOPE99")


def test_maintenance_arena_and_archived_owner_cannot_book(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    arena.set_arena_status(yard_store, actor="jo", ref=refs["arena"], status="maintenance")
    with pytest.raises(ConflictError):
        book(yard_store, refs)
    arena.set_arena_status(yard_store, actor="jo", ref=refs["arena"], status="active")
    archived = make_owner(yard_store, name="Old Owner")
    transition_owner(yard_store, actor="jo", ref=str(archived["ref"]), to_status="archived")
    with pytest.raises(ConflictError):
        book(yard_store, refs, owner_ref=str(archived["ref"]))


def test_booking_lifecycle_transitions(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    with pytest.raises(ConflictError):
        arena.complete_booking(yard_store, actor="jo", ref=ref, at=AT)
    confirmed = arena.confirm_booking(yard_store, actor="jo", ref=ref, at=AT)
    assert confirmed["status"] == "confirmed"
    assert confirmed["hold_expires_at"] is None
    completed = arena.complete_booking(yard_store, actor="jo", ref=ref, at=AT)
    assert completed["status"] == "completed"
    with pytest.raises(ConflictError) as exc:
        arena.cancel_booking(yard_store, actor="jo", ref=ref, at=AT)
    assert "completed -> cancelled" in str(exc.value.detail)
    other = book(
        yard_store,
        refs,
        starts_at="2027-01-12T10:00:00Z",
        ends_at="2027-01-12T11:00:00Z",
    )
    cancelled = arena.cancel_booking(
        yard_store, actor="jo", ref=str(other["ref"]), at=AT, reason="lame horse"
    )
    assert cancelled["cancel_reason"] == "lame horse"


def test_hold_expiry_sweep_and_late_confirm(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    booking = book(yard_store, refs)
    ref = str(booking["ref"])
    early = arena.sweep_holds(yard_store, actor="jo", at="2027-01-03T07:59:00Z")
    assert early["expired_count"] == 0
    with pytest.raises(ConflictError):
        arena.confirm_booking(yard_store, actor="jo", ref=ref, at="2027-01-03T08:00:00Z")
    swept = arena.sweep_holds(yard_store, actor="jo", at="2027-01-03T08:00:00Z")
    assert swept["expired"] == [ref]
    assert arena.get_booking(yard_store, ref)["status"] == "expired"
    again = arena.sweep_holds(yard_store, actor="jo", at="2027-01-04T08:00:00Z")
    assert again["expired_count"] == 0
    rebooked = book(yard_store, refs, at="2027-01-04T08:00:00Z")
    assert rebooked["status"] == "held"


def test_list_bookings_filters_and_sort(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    book(yard_store, refs, confirm=True)
    book(
        yard_store,
        refs,
        purpose="clinic",
        starts_at="2027-01-10T13:00:00Z",
        ends_at="2027-01-10T14:00:00Z",
    )
    page = arena.list_bookings(yard_store, page=Page(), sort="-fee_cents")
    assert page["total"] == 2
    items = page["items"]
    assert isinstance(items, list)
    assert items[0]["purpose"] == "clinic"
    held = arena.list_bookings(yard_store, page=Page(), status="held")
    assert held["total"] == 1
    by_owner = arena.list_bookings(yard_store, page=Page(), owner_ref=refs["owner"])
    assert by_owner["total"] == 2
    with pytest.raises(ValidationError):
        arena.list_bookings(yard_store, page=Page(), sort="owner")
    with pytest.raises(NotFoundError):
        arena.get_booking(yard_store, "ABK-NOPE99")
