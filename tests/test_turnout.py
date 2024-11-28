"""Turnout groups: creation rules, capacity, membership, archive."""

import pytest

from conftest import seed_refs
from hoofline import turnout
from hoofline.errors import ConflictError, NotFoundError
from hoofline.paddocks import add_paddock, set_paddock_status
from hoofline.records import Page
from hoofline.store import Store


@pytest.fixture(autouse=True)
def _seed_horses(yard_store: Store) -> None:
    seed_refs(yard_store, horses=(7, 8, 9))


def _group(store: Store, capacity: int = 2) -> int:
    paddock = add_paddock(
        store, actor="sam", name="Top", area_m2=8000, capacity_horses=capacity, surface="grass"
    )
    group = turnout.create_group(
        store, actor="sam", name="Morning", paddock_id=int(str(paddock["id"]))
    )
    return int(str(group["id"]))


def _add(store: Store, group_id: int, horse_id: int) -> dict[str, object]:
    return turnout.add_horse(store, actor="sam", group_id=group_id, horse_id=horse_id)


def test_create_group_on_open_paddock(yard_store: Store) -> None:
    group = turnout.get_group(yard_store, _group(yard_store))
    assert group["status"] == "active" and group["horse_ids"] == []


def test_resting_paddock_takes_no_new_groups(yard_store: Store) -> None:
    paddock = add_paddock(
        yard_store, actor="sam", name="Top", area_m2=8000, capacity_horses=2, surface="grass"
    )
    set_paddock_status(
        yard_store, actor="sam", paddock_id=int(str(paddock["id"])), target="resting"
    )
    with pytest.raises(ConflictError, match="resting"):
        turnout.create_group(
            yard_store, actor="sam", name="Morning", paddock_id=int(str(paddock["id"]))
        )


def test_capacity_overflow_rejected(yard_store: Store) -> None:
    group_id = _group(yard_store, capacity=2)
    _add(yard_store, group_id, 7)
    _add(yard_store, group_id, 8)
    with pytest.raises(ConflictError, match="capacity"):
        _add(yard_store, group_id, 9)
    assert turnout.get_group(yard_store, group_id)["horse_ids"] == [7, 8]


def test_duplicate_and_remove_horse(yard_store: Store) -> None:
    group_id = _group(yard_store)
    _add(yard_store, group_id, 7)
    with pytest.raises(ConflictError, match="already in group"):
        _add(yard_store, group_id, 7)
    removed = turnout.remove_horse(yard_store, actor="sam", group_id=group_id, horse_id=7)
    assert removed["horse_ids"] == []
    with pytest.raises(NotFoundError, match="not in group"):
        turnout.remove_horse(yard_store, actor="sam", group_id=group_id, horse_id=7)


def test_archive_group_is_terminal(yard_store: Store) -> None:
    group_id = _group(yard_store)
    _add(yard_store, group_id, 7)
    archived = turnout.archive_group(yard_store, actor="sam", group_id=group_id)
    assert archived["status"] == "archived" and archived["horse_ids"] == [7]
    with pytest.raises(ConflictError, match="archived"):
        _add(yard_store, group_id, 8)
    with pytest.raises(ConflictError, match="archived to archived"):
        turnout.archive_group(yard_store, actor="sam", group_id=group_id)
    page = turnout.list_groups(yard_store, page=Page(), status="archived")
    assert page["total"] == 1
    items = page["items"]
    assert isinstance(items, list) and items[0]["member_count"] == 1
