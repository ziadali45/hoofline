"""Shared tack test fixtures: items, owners, horses with shares.

Owners/horses come from conftest helpers; ownership shares are set
through the horse service so owner-owned tack assignment exercises
the real ``horse_owners`` rows.
"""

from __future__ import annotations

from tests.conftest import make_horse, make_owner

from hoofline import tack_items
from hoofline.horse_records import set_shares
from hoofline.store import Store


def make_item(store: Store, **over: object) -> dict[str, object]:
    """A yard-owned good saddle bought 2024-01-15 for $1,200.00."""
    args: dict[str, object] = {
        "actor": "jo",
        "kind": "saddle",
        "name": "County GP",
        "size": "17.5in MW",
        "owner_ref": None,
        "condition": "good",
        "purchase_cents": 120_000,
        "purchased_on": "2024-01-15",
    }
    args.update(over)
    return tack_items.add_item(store, **args)  # type: ignore[arg-type]


def tack_setup(store: Store) -> dict[str, str]:
    """Owner Sam with horse Amber (100%), plus a second owner/horse."""
    owner = make_owner(store)
    horse = make_horse(store)
    set_shares(store, actor="jo", horse_ref=str(horse["ref"]),
               shares=[(int(str(owner["id"])), 10_000, True)])
    other = make_owner(store, name="Ana Ruiz", email="ana@example.com")
    other_horse = make_horse(store, name="Brio")
    set_shares(store, actor="jo", horse_ref=str(other_horse["ref"]),
               shares=[(int(str(other["id"])), 10_000, True)])
    return {"owner": str(owner["ref"]), "horse": str(horse["ref"]),
            "other_owner": str(other["ref"]), "other_horse": str(other_horse["ref"])}
