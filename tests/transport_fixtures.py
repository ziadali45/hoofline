"""Shared transport test fixtures: vehicle, owners, horses, driver.

Owners/horses come from conftest helpers; ownership shares are set
through the horse service so primary-owner splits exercise the real
``horse_owners`` rows. The driver is a seeded ``users`` row with the
manager role (there is no user service on this base).
"""

from __future__ import annotations

from conftest import make_horse, make_owner

from hoofline import transport
from hoofline.horses import set_horse_owners
from hoofline.store import Store

START = "2027-02-01T08:00:00Z"
END = "2027-02-01T18:00:00Z"


def seed_driver(store: Store, username: str = "mia", role: str = "manager") -> None:
    stamp = "2026-01-01T00:00:00Z"
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO users (username, display_name, role, is_active,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 1, ?, 'seed', ?, 'seed')",
            (username, username.title(), role, stamp, stamp),
        )


def make_vehicle(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "name": "Big Lorry",
        "kind": "lorry",
        "capacity_horses": 4,
        "plate": "AB123",
        "base_cents": 5000,
        "per_km_cents": 80,
    }
    args.update(over)
    return transport.add_vehicle(store, **args)  # type: ignore[arg-type]


def make_box(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "name": "Travelling Box 1",
        "capacity_horses": 2,
        "daily_cents": 1500,
    }
    args.update(over)
    return transport.add_hire_box(store, **args)  # type: ignore[arg-type]
