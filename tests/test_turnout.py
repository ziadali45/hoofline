"""Turnout groups: creation rules, capacity, membership, archive."""

import pytest

from hoofline.errors import ConflictError, NotFoundError
from hoofline.paddocks import add_paddock, set_paddock_status
from hoofline.records import Page
from hoofline.store import Store
from hoofline.turnout import (
    add_horse,
    archive_group,
    create_group,
    get_group,
    list_groups,
    remove_horse,
)


def _group(store: Store, capacity: int = 2) -> int:
    paddock = add_paddock(store, actor="sam", name="Top", area_m2=8000,
                          capacity_horses=capacity, surface="grass")
    group = create_group(store, actor="sam", name="Morning",
                         paddock_id=int(str(paddock["id"])))
    return int(str(group["id"]))


def test_create_group_on_open_paddock(yard_store: Store) -> None:
    group_id = _group(yard_store)
    group = get_group(yard_store, group_id)
    assert group["status"] == "active" and group["horse_ids"] == []


def test_resting_paddock_takes_no_new_groups(yard_store: Store) -> None:
    paddock = add_paddock(yard_store, actor="sam", name="Top", area_m2=8000,
                          capacity_horses=2, surface="grass")
    set_paddock_status(yard_store, actor="sam", paddock_id=int(str(paddock["id"])),
                       target="resting")
    with pytest.raises(ConflictError, match="resting"):
        create_group(yard_store, actor="sam", name="Morning",
                     paddock_id=int(str(paddock["id"])))


def test_capacity_overflow_rejected(yard_store: Store) -> None:
    group_id = _group(yard_store, capacity=2)
    add_horse(yard_store, actor="sam", group_id=group_id, horse_id=7)
    add_horse(yard_store, actor="sam", group_id=group_id, horse_id=8)
    with pytest.raises(ConflictError, match="capacity"):
        add_horse(yard_store, actor="sam", group_id=group_id, horse_id=9)
    assert get_group(yard_store, group_id)["horse_ids"] == [7, 8]
