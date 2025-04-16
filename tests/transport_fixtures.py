"""Shared transport test fixtures: vehicle, owners, horses, driver.

Owners/horses come from conftest helpers; ownership shares are set
through the horse service so primary-owner splits exercise the real
``horse_owners`` rows. The driver is a seeded ``users`` row with the
manager role (there is no user service on this base).
"""

from __future__ import annotations

from tests.conftest import make_horse, make_owner

from hoofline import transport
from hoofline.horse_records import set_shares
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


def own_horse(store: Store, horse_ref: str, owner_id: int) -> None:
    """Give a horse one primary owner at 10000 bp."""
    set_shares(store, horse_ref, actor="jo", shares=[(owner_id, 10000, True)])


def transport_setup(store: Store) -> dict[str, object]:
    """Vehicle (cap 4), two owners, two horses owned one apiece, driver."""
    seed_driver(store)
    vehicle = make_vehicle(store)
    owner_a = make_owner(store, "Ana Ruiz")
    owner_b = make_owner(store, "Ben Cole")
    horse_a = make_horse(store, "Amber")
    horse_b = make_horse(store, "Brio")
    own_horse(store, str(horse_a["ref"]), int(str(owner_a["id"])))
    own_horse(store, str(horse_b["ref"]), int(str(owner_b["id"])))
    return {
        "vehicle": vehicle,
        "owner_a": owner_a,
        "owner_b": owner_b,
        "horse_a": horse_a,
        "horse_b": horse_b,
    }


def book(store: Store, refs: dict[str, object], **over: object) -> dict[str, object]:
    """Book both setup horses on the setup vehicle, external driver."""
    vehicle = refs["vehicle"]
    owner = refs["owner_a"]
    assert isinstance(vehicle, dict) and isinstance(owner, dict)
    args: dict[str, object] = {
        "actor": "jo",
        "vehicle_ref": vehicle["ref"],
        "owner_ref": owner["ref"],
        "starts_at": START,
        "ends_at": END,
        "purpose": "show",
        "horse_refs": [refs["horse_a"]["ref"], refs["horse_b"]["ref"]],  # type: ignore[index]
        "external_driver": "Rita Fox",
    }
    args.update(over)
    return transport.book_transport(store, **args)  # type: ignore[arg-type]


def add_leg(store: Store, ref: str, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "ref": ref,
        "from_place": "Yard",
        "to_place": "Showground",
        "distance_km_x10": 125,
        "depart_at": "2027-02-01T08:30:00Z",
        "arrive_at": "2027-02-01T10:00:00Z",
    }
    args.update(over)
    return transport.add_leg(store, **args)  # type: ignore[arg-type]
