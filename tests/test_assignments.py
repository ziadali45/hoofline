"""Box assignments: overlap both ways, touching, isolation, ending."""

import pytest

from conftest import seed_refs
from hoofline.assignments import assign_box, list_assignments, unassign_box
from hoofline.boxes import add_box, set_box_status
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


@pytest.fixture(autouse=True)
def _seed_horses(yard_store: Store) -> None:
    seed_refs(yard_store, horses=(7, 8, 9))


def _box(store: Store, name: str, kind: str = "standard") -> int:
    box = add_box(store, actor="sam", barn="North", name=name, size_m2_x10=144, kind=kind)
    return int(str(box["id"]))


def test_double_booked_box_and_horse_conflict(yard_store: Store) -> None:
    first, second = _box(yard_store, "B1"), _box(yard_store, "B2")
    assign_box(
        yard_store,
        actor="sam",
        box_id=first,
        horse_id=7,
        from_date="2027-01-01",
        to_date="2027-02-01",
    )
    with pytest.raises(ConflictError, match="box already assigned"):
        assign_box(
            yard_store,
            actor="sam",
            box_id=first,
            horse_id=8,
            from_date="2027-01-15",
            to_date="2027-03-01",
        )
    with pytest.raises(ConflictError, match="horse already assigned"):
        assign_box(
            yard_store,
            actor="sam",
            box_id=second,
            horse_id=7,
            from_date="2027-01-15",
            to_date="2027-03-01",
        )


def test_touching_ranges_allowed(yard_store: Store) -> None:
    box_id = _box(yard_store, "B1")
    assign_box(
        yard_store,
        actor="sam",
        box_id=box_id,
        horse_id=7,
        from_date="2027-01-01",
        to_date="2027-02-01",
    )
    nxt = assign_box(
        yard_store,
        actor="sam",
        box_id=box_id,
        horse_id=7,
        from_date="2027-02-01",
        to_date="2027-03-01",
    )
    assert nxt["from_date"] == "2027-02-01"
    before = assign_box(
        yard_store,
        actor="sam",
        box_id=box_id,
        horse_id=9,
        from_date="2026-12-01",
        to_date="2027-01-01",
    )
    assert before["horse_id"] == 9


def test_open_ended_assignment_blocks_future(yard_store: Store) -> None:
    box_id = _box(yard_store, "B1")
    assign_box(yard_store, actor="sam", box_id=box_id, horse_id=7, from_date="2027-01-01")
    with pytest.raises(ConflictError, match="already assigned"):
        assign_box(
            yard_store,
            actor="sam",
            box_id=box_id,
            horse_id=8,
            from_date="2030-01-01",
            to_date="2030-02-01",
        )


def test_isolation_box_requires_flag(yard_store: Store) -> None:
    box_id = _box(yard_store, "ISO1", kind="isolation")
    with pytest.raises(ConflictError, match="isolation"):
        assign_box(yard_store, actor="sam", box_id=box_id, horse_id=7, from_date="2027-01-01")
    ok = assign_box(
        yard_store,
        actor="sam",
        box_id=box_id,
        horse_id=7,
        from_date="2027-01-01",
        horse_isolation=True,
    )
    assert ok["horse_isolation"] == 1


def test_maintenance_box_cannot_be_assigned(yard_store: Store) -> None:
    box_id = _box(yard_store, "B1")
    set_box_status(yard_store, actor="sam", box_id=box_id, target="maintenance")
    with pytest.raises(ConflictError, match="maintenance"):
        assign_box(yard_store, actor="sam", box_id=box_id, horse_id=7, from_date="2027-01-01")


def test_assign_validation(yard_store: Store) -> None:
    box_id = _box(yard_store, "B1")
    with pytest.raises(ValidationError, match="horse_id"):
        assign_box(yard_store, actor="sam", box_id=box_id, horse_id=0, from_date="2027-01-01")
    with pytest.raises(ValidationError, match="to_date"):
        assign_box(
            yard_store,
            actor="sam",
            box_id=box_id,
            horse_id=7,
            from_date="2027-02-01",
            to_date="2027-02-01",
        )
    with pytest.raises(ValidationError, match="from_date"):
        assign_box(yard_store, actor="sam", box_id=box_id, horse_id=7, from_date="01/02/2027")


def test_unassign_ends_and_frees_box(yard_store: Store) -> None:
    box_id = _box(yard_store, "B1")
    row = assign_box(yard_store, actor="sam", box_id=box_id, horse_id=7, from_date="2027-01-01")
    ended = unassign_box(
        yard_store, actor="jo", assignment_id=int(str(row["id"])), to_date="2027-01-20"
    )
    assert ended["status"] == "ended" and ended["to_date"] == "2027-01-20"
    nxt = assign_box(yard_store, actor="sam", box_id=box_id, horse_id=8, from_date="2027-01-20")
    assert nxt["horse_id"] == 8
    with pytest.raises(ConflictError, match="ended to ended"):
        unassign_box(
            yard_store, actor="jo", assignment_id=int(str(row["id"])), to_date="2027-02-01"
        )
    page = list_assignments(yard_store, page=Page(), horse_id=7)
    assert page["total"] == 1
