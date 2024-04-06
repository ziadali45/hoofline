"""Paddocks: creation, validation, rest/reopen/retire, listing."""

import pytest

from hoofline.errors import ConflictError, ValidationError
from hoofline.paddocks import add_paddock, get_paddock, list_paddocks, set_paddock_status
from hoofline.records import Page
from hoofline.store import Store
from hoofline.turnout import create_group


def _paddock(store: Store, name: str = "Top Field", capacity: int = 4) -> dict[str, object]:
    return add_paddock(store, actor="sam", name=name, area_m2=8000,
                       capacity_horses=capacity, surface="grass")


def test_add_paddock_ref_and_defaults(yard_store: Store) -> None:
    paddock = _paddock(yard_store)
    assert str(paddock["ref"]).startswith("PAD-")
    assert paddock["status"] == "open"
    assert get_paddock(yard_store, int(str(paddock["id"])))["capacity_horses"] == 4


def test_add_paddock_duplicate_name_conflicts(yard_store: Store) -> None:
    _paddock(yard_store)
    with pytest.raises(ConflictError, match="already exists"):
        _paddock(yard_store)


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"actor": ""}, "actor"),
        ({"area_m2": 99}, "area_m2"),
        ({"capacity_horses": 0}, "capacity_horses"),
        ({"capacity_horses": 101}, "capacity_horses"),
        ({"surface": "concrete"}, "surface"),
    ],
)
def test_add_paddock_validation(
    yard_store: Store, kwargs: dict[str, object], match: str
) -> None:
    base: dict[str, object] = {
        "actor": "sam", "name": "Top", "area_m2": 8000,
        "capacity_horses": 4, "surface": "grass",
    }
    with pytest.raises(ValidationError, match=match):
        add_paddock(yard_store, **{**base, **kwargs})  # type: ignore[arg-type]
