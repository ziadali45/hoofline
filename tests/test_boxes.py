"""Boxes: creation, validation, status transitions, occupancy."""

import pytest

from conftest import seed_refs
from hoofline.assignments import assign_box
from hoofline.boxes import add_box, get_box, list_boxes, set_box_status
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


@pytest.fixture(autouse=True)
def _seed_horses(yard_store: Store) -> None:
    seed_refs(yard_store, horses=(7, 11))


def _box(store: Store, name: str = "B1", kind: str = "standard") -> dict[str, object]:
    return add_box(store, actor="sam", barn="North", name=name, size_m2_x10=144, kind=kind)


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
def test_add_box_validation(yard_store: Store, kwargs: dict[str, object], match: str) -> None:
    base: dict[str, object] = {
        "actor": "sam",
        "barn": "North",
        "name": "B1",
        "size_m2_x10": 144,
        "kind": "standard",
    }
    with pytest.raises(ValidationError, match=match):
        add_box(yard_store, **{**base, **kwargs})  # type: ignore[arg-type]


def test_box_status_transitions(yard_store: Store) -> None:
    box = _box(yard_store)
    box_id = int(str(box["id"]))
    moved = set_box_status(yard_store, actor="sam", box_id=box_id, target="maintenance")
    assert moved["status"] == "maintenance"
    with pytest.raises(ConflictError, match="maintenance to retired"):
        set_box_status(yard_store, actor="sam", box_id=box_id, target="retired")
    back = set_box_status(yard_store, actor="sam", box_id=box_id, target="available")
    assert back["status"] == "available"
    retired = set_box_status(yard_store, actor="sam", box_id=box_id, target="retired")
    assert retired["status"] == "retired"
    with pytest.raises(ConflictError, match="retired to available"):
        set_box_status(yard_store, actor="sam", box_id=box_id, target="available")


def test_maintenance_blocked_by_assignment(yard_store: Store) -> None:
    box = _box(yard_store)
    box_id = int(str(box["id"]))
    assign_box(
        yard_store,
        actor="sam",
        box_id=box_id,
        horse_id=11,
        from_date="2027-01-03",
        to_date="2027-02-03",
    )
    with pytest.raises(ConflictError, match="current or future"):
        set_box_status(
            yard_store,
            actor="sam",
            box_id=box_id,
            target="maintenance",
            on_date="2027-01-15",
        )
    moved = set_box_status(  # after the assignment ends, allowed again
        yard_store,
        actor="sam",
        box_id=box_id,
        target="maintenance",
        on_date="2027-02-03",
    )
    assert moved["status"] == "maintenance"


def test_list_boxes_occupancy_and_filters(yard_store: Store) -> None:
    first, second = _box(yard_store, "B1"), _box(yard_store, "B2")
    assign_box(
        yard_store,
        actor="sam",
        box_id=int(str(first["id"])),
        horse_id=7,
        from_date="2027-01-01",
        to_date="2027-02-01",
    )
    page = list_boxes(yard_store, page=Page(limit=10), on_date="2027-01-15")
    items = page["items"]
    assert isinstance(items, list) and page["total"] == 2
    by_name = {str(item["name"]): item for item in items}
    assert by_name["B1"]["occupied_horse_id"] == 7
    assert by_name["B2"]["occupied_horse_id"] is None and second["name"] == "B2"
    filtered = list_boxes(yard_store, page=Page(), barn="South", on_date="2027-01-15")
    assert filtered["total"] == 0
    with pytest.raises(ValidationError, match="sort"):
        list_boxes(yard_store, page=Page(), sort="password")
    with pytest.raises(NotFoundError, match="box not found"):
        get_box(yard_store, 999)
