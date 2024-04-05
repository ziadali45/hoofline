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
    assert str(item["ref"]).startswith("STK-")
    assert item["name"] == "Meadow Hay"
    assert item["status"] == "active"
    assert item["on_hand_x100"] == 0
    assert item["needs_reorder"] is True


def test_add_item_rejects_blank_actor_and_bad_vocab(yard_store: Store) -> None:
    with pytest.raises(ValidationError):
        feed.add_item(yard_store, actor="  ", name="Oats", kind="feed",
                      unit="kg", reorder_level_x100=0)
    with pytest.raises(ValidationError):
        feed.add_item(yard_store, actor="sam", name="Oats", kind="grain",
                      unit="kg", reorder_level_x100=0)
    with pytest.raises(ValidationError):
        feed.add_item(yard_store, actor="sam", name="Oats", kind="feed",
                      unit="kg", reorder_level_x100=-1)


def test_duplicate_name_and_kind_conflicts(yard_store: Store) -> None:
    _item(yard_store)
    with pytest.raises(ConflictError):
        _item(yard_store)
    other = feed.add_item(
        yard_store, actor="sam", name="Oats", kind="supplement",
        unit="scoop", reorder_level_x100=0,
    )
    assert other["kind"] == "supplement"
