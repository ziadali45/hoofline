"""Feed stock service: items, movements, plans, counts, metrics."""

import pytest

from hoofline import feed
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _item(store: Store, name: str = "Oats", reorder: int = 500) -> str:
    item = feed.add_item(
        store, actor="sam", name=name, kind="feed", unit="kg",
        reorder_level_x100=reorder,
    )
    return str(item["ref"])


def _stocked(store: Store, qty: int = 2000, cost: int = 250) -> str:
    ref = _item(store)
    feed.receive(store, actor="sam", ref=ref, qty_x100=qty, unit_cost_cents=cost)
    return ref


def test_add_item_reference_and_defaults(yard_store: Store) -> None:
    item = feed.add_item(
        yard_store, actor="sam", name=" Meadow Hay ", kind="hay",
        unit="bale", reorder_level_x100=1000,
    )
