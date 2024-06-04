"""Box assignments: overlap both ways, touching, isolation, ending."""

import pytest

from hoofline.boxes import add_box, assign_box, list_assignments, set_box_status, unassign_box
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _box(store: Store, name: str, kind: str = "standard") -> int:
    box = add_box(store, actor="sam", barn="North", name=name, size_m2_x10=144, kind=kind)
    return int(str(box["id"]))


def test_double_booked_box_and_horse_conflict(yard_store: Store) -> None:
    first, second = _box(yard_store, "B1"), _box(yard_store, "B2")
    assign_box(yard_store, actor="sam", box_id=first, horse_id=7,
               from_date="2027-01-01", to_date="2027-02-01")
    with pytest.raises(ConflictError, match="box already assigned"):
        assign_box(yard_store, actor="sam", box_id=first, horse_id=8,
                   from_date="2027-01-15", to_date="2027-03-01")
    with pytest.raises(ConflictError, match="horse already assigned"):
        assign_box(yard_store, actor="sam", box_id=second, horse_id=7,
                   from_date="2027-01-15", to_date="2027-03-01")


def test_touching_ranges_allowed(yard_store: Store) -> None:
    box_id = _box(yard_store, "B1")
    assign_box(yard_store, actor="sam", box_id=box_id, horse_id=7,
               from_date="2027-01-01", to_date="2027-02-01")
    nxt = assign_box(yard_store, actor="sam", box_id=box_id, horse_id=7,
                     from_date="2027-02-01", to_date="2027-03-01")
    assert nxt["from_date"] == "2027-02-01"
    before = assign_box(yard_store, actor="sam", box_id=box_id, horse_id=9,
                        from_date="2026-12-01", to_date="2027-01-01")
    assert before["horse_id"] == 9


def test_open_ended_assignment_blocks_future(yard_store: Store) -> None:
    box_id = _box(yard_store, "B1")
    assign_box(yard_store, actor="sam", box_id=box_id, horse_id=7, from_date="2027-01-01")
    with pytest.raises(ConflictError, match="already assigned"):
        assign_box(yard_store, actor="sam", box_id=box_id, horse_id=8,
                   from_date="2030-01-01", to_date="2030-02-01")
