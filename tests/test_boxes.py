"""Boxes: creation, validation, status transitions, occupancy."""

import pytest

from hoofline.boxes import add_box, assign_box, get_box, list_boxes, set_box_status
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _box(store: Store, name: str = "B1", kind: str = "standard") -> dict[str, object]:
    return add_box(
        store, actor="sam", barn="North", name=name, size_m2_x10=144, kind=kind
    )


def test_add_box_ref_and_defaults(yard_store: Store) -> None:
    box = _box(yard_store)
    assert str(box["ref"]).startswith("BOX-")
    assert box["status"] == "available"
    assert box["created_by"] == "sam"
    assert get_box(yard_store, int(str(box["id"])))["name"] == "B1"


def test_add_box_duplicate_barn_name_conflicts(yard_store: Store) -> None:
    _box(yard_store)
    with pytest.raises(ConflictError, match="already exists"):
        _box(yard_store)
    other = add_box(
        yard_store, actor="sam", barn="South", name="B1", size_m2_x10=144, kind="standard"
    )
    assert other["barn"] == "South"


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"actor": "  "}, "actor"),
        ({"barn": ""}, "barn"),
        ({"size_m2_x10": 49}, "size_m2_x10"),
        ({"size_m2_x10": 1001}, "size_m2_x10"),
        ({"size_m2_x10": True}, "size_m2_x10"),
        ({"kind": "luxury"}, "kind"),
    ],
)
def test_add_box_validation(
    yard_store: Store, kwargs: dict[str, object], match: str
) -> None:
    base: dict[str, object] = {
        "actor": "sam", "barn": "North", "name": "B1",
        "size_m2_x10": 144, "kind": "standard",
    }
    with pytest.raises(ValidationError, match=match):
        add_box(yard_store, **{**base, **kwargs})  # type: ignore[arg-type]
