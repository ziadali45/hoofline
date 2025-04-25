"""Arena bookings (migration 51): fees, overlap, capacity, holds."""

from __future__ import annotations

import pytest
from conftest import arena_setup, make_owner

from hoofline import arena
from hoofline.errors import ConflictError, NotFoundError, ValidationError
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
