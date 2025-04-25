"""Arena blocks and weekly series (migrations 52-53)."""

from __future__ import annotations

import pytest
from conftest import arena_setup
from test_arena_bookings import book

from hoofline import arena
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def add_block(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "arena_ref": refs["arena"],
        "starts_at": "2027-01-10T09:00:00Z",
        "ends_at": "2027-01-10T12:00:00Z",
        "kind": "maintenance",
        "reason": "surface levelling",
    }
    args.update(over)
    return arena.add_block(store, **args)  # type: ignore[arg-type]


def test_block_conflicts_with_booking_and_vice_versa(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    block = add_block(yard_store, refs)
    assert str(block["ref"]).startswith("BLK-")
    assert block["duration_min"] == 180
    with pytest.raises(ConflictError) as exc:
        book(yard_store, refs)
    assert str(block["ref"]) in str(exc.value.detail)
    touching = book(
        yard_store,
        refs,
        starts_at="2027-01-10T12:00:00Z",
        ends_at="2027-01-10T13:00:00Z",
    )
    assert touching["status"] == "held"
    with pytest.raises(ConflictError):
        add_block(
            yard_store,
            refs,
            kind="event",
            reason="show",
            starts_at="2027-01-10T12:30:00Z",
            ends_at="2027-01-10T14:00:00Z",
        )


def test_block_cancel_list_and_validation(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    block = add_block(yard_store, refs)
    cancelled = arena.cancel_block(
        yard_store, actor="jo", ref=str(block["ref"]), reason="done early"
    )
    assert cancelled["status"] == "cancelled"
    assert cancelled["cancel_reason"] == "done early"
    with pytest.raises(ConflictError):
        arena.cancel_block(yard_store, actor="jo", ref=str(block["ref"]))
    freed = book(yard_store, refs)
    assert freed["status"] == "held"
    page = arena.list_blocks(yard_store, page=Page(), status="cancelled")
    assert page["total"] == 1
    with pytest.raises(ValidationError):
        add_block(
            yard_store,
            refs,
            kind="party",
            starts_at="2027-01-20T09:00:00Z",
            ends_at="2027-01-20T10:00:00Z",
        )
    with pytest.raises(ValidationError):
        add_block(
            yard_store,
            refs,
            reason=" ",
            starts_at="2027-01-20T09:00:00Z",
            ends_at="2027-01-20T10:00:00Z",
        )
    with pytest.raises(NotFoundError):
        arena.get_block(yard_store, "BLK-NOPE99")


def series(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "arena_ref": refs["arena"],
        "owner_ref": refs["owner"],
        "purpose": "schooling",
        "weekday": 0,
        "start_time": "10:00",
        "duration_min": 60,
        "from_date": "2027-01-04",
        "to_date": "2027-01-25",
        "riders_count": 2,
    }
    args.update(over)
    return arena.create_series(store, **args)  # type: ignore[arg-type]


def test_series_materializes_confirmed_bookings(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    created = series(yard_store, refs)
    assert str(created["ref"]).startswith("SER-")
    bookings = created["created"]
    assert isinstance(bookings, list)
    assert [b["starts_at"] for b in bookings] == [
        "2027-01-04T10:00:00Z",
        "2027-01-11T10:00:00Z",
        "2027-01-18T10:00:00Z",
        "2027-01-25T10:00:00Z",
    ]
    assert all(b["status"] == "confirmed" for b in bookings)
    assert all(b["series_ref"] == created["ref"] for b in bookings)
    assert created["skipped"] == []
    assert created["bookings_by_status"] == {"confirmed": 4}


def test_series_conflict_rolls_back_without_skip(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    book(
        yard_store,
        refs,
        confirm=True,
        starts_at="2027-01-11T10:00:00Z",
        ends_at="2027-01-11T11:00:00Z",
    )
    with pytest.raises(ConflictError) as exc:
        series(yard_store, refs)
    assert "2027-01-11" in str(exc.value.detail)
    assert arena.list_series(yard_store, page=Page())["total"] == 0
    assert arena.list_bookings(yard_store, page=Page())["total"] == 1


def test_series_skip_conflicts_reports_each_date(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    add_block(
        yard_store,
        refs,
        starts_at="2027-01-18T09:00:00Z",
        ends_at="2027-01-18T12:00:00Z",
    )
    created = series(yard_store, refs, skip_conflicts=True)
    bookings = created["created"]
    assert isinstance(bookings, list)
    assert len(bookings) == 3
    skipped = created["skipped"]
    assert isinstance(skipped, list)
    assert skipped[0]["date"] == "2027-01-18"
    assert str(skipped[0]["conflict"]).startswith("block:")


def test_series_validation(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    with pytest.raises(ValidationError):
        series(yard_store, refs, weekday=7)
    with pytest.raises(ValidationError):
        series(yard_store, refs, start_time="24:00")
    with pytest.raises(ValidationError):
        series(yard_store, refs, start_time="10:60")
    with pytest.raises(ValidationError):
        series(yard_store, refs, duration_min=10)
    with pytest.raises(ValidationError):
        series(yard_store, refs, from_date="2027-01-25", to_date="2027-01-04")
    with pytest.raises(ValidationError):
        # Tuesday-only range with no Tuesday in it.
        series(yard_store, refs, weekday=1, from_date="2027-01-04", to_date="2027-01-04")
    with pytest.raises(ConflictError):
        series(yard_store, refs, purpose="clinic", riders_count=5)


def test_series_cancel_keeps_completed(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    created = series(yard_store, refs)
    bookings = created["created"]
    assert isinstance(bookings, list)
    arena.complete_booking(yard_store, actor="jo", ref=str(bookings[0]["ref"]))
    cancelled = arena.cancel_series(
        yard_store, actor="jo", ref=str(created["ref"]), reason="season over"
    )
    assert cancelled["status"] == "cancelled"
    assert cancelled["cancelled_bookings"] == 3
    assert cancelled["bookings_by_status"] == {"cancelled": 3, "completed": 1}
    with pytest.raises(ConflictError):
        arena.cancel_series(yard_store, actor="jo", ref=str(created["ref"]))
    page = arena.list_series(yard_store, page=Page(), status="cancelled")
    assert page["total"] == 1
    with pytest.raises(NotFoundError):
        arena.get_series(yard_store, "SER-NOPE99")
