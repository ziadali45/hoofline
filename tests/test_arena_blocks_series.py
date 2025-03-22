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
