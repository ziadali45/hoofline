"""Yard report: occupancy arithmetic, metrics, health invariants."""

import pytest

from conftest import seed_refs
from hoofline.assignments import assign_box
from hoofline.boxes import add_box, set_box_status
from hoofline.paddocks import add_paddock
from hoofline.store import Store
from hoofline.turnout import add_horse, create_group
from hoofline.turnout_sessions import turnout_out
from hoofline.yard_report import occupancy, yard_health, yard_metrics


@pytest.fixture(autouse=True)
def _seed_horses(yard_store: Store) -> None:
    seed_refs(yard_store, horses=(7, 8, 9))


def _seed(store: Store) -> None:
    first = add_box(store, actor="sam", barn="North", name="B1", size_m2_x10=144, kind="standard")
    add_box(store, actor="sam", barn="North", name="B2", size_m2_x10=144, kind="standard")
    third = add_box(store, actor="sam", barn="North", name="B3", size_m2_x10=144, kind="standard")
    set_box_status(
        store, actor="sam", box_id=int(str(third["id"])), target="maintenance", on_date="2027-01-01"
    )
    assign_box(
        store,
        actor="sam",
        box_id=int(str(first["id"])),
        horse_id=7,
        from_date="2027-01-01",
        to_date="2027-02-01",
    )


def test_occupancy_counts_and_bp(yard_store: Store) -> None:
    _seed(yard_store)
    report = occupancy(yard_store, on_date="2027-01-15")
    assert report["boxes_total"] == 3
    assert report["boxes_occupied"] == 1
    assert report["boxes_available"] == 2  # maintenance excluded
    assert report["occupancy_numerator"] == 1
    assert report["occupancy_denominator"] == 2
    assert report["occupancy_bp"] == 5000
    empty = occupancy(yard_store, on_date="2027-03-01")
    assert empty["boxes_occupied"] == 0 and empty["occupancy_bp"] == 0


def test_occupancy_no_available_boxes_bp_none(yard_store: Store) -> None:
    report = occupancy(yard_store, on_date="2027-01-15")
    assert report["boxes_available"] == 0 and report["occupancy_bp"] is None


def test_metrics_and_health_ok(yard_store: Store) -> None:
    _seed(yard_store)
    paddock = add_paddock(
        yard_store, actor="sam", name="Top", area_m2=8000, capacity_horses=4, surface="grass"
    )
    group = create_group(
        yard_store, actor="sam", name="Morning", paddock_id=int(str(paddock["id"]))
    )
    add_horse(yard_store, actor="sam", group_id=int(str(group["id"])), horse_id=9)
    turnout_out(
        yard_store,
        actor="sam",
        group_id=int(str(group["id"])),
        yard_date="2027-01-15",
        out_at="2027-01-15T08:00:00Z",
    )
    metrics = yard_metrics(yard_store)
    counters = metrics["counters"]
    assert isinstance(counters, dict)
    assert counters["yard_boxes_total"] == 3
    assert counters["yard_boxes_maintenance"] == 1
    assert counters["yard_turnout_sessions_out"] == 1
    assert counters["yard_horses_out"] == 1
    health = yard_health(yard_store, on_date="2027-01-15")
    assert health["status"] == "ok" and health["stale_open_sessions"] == 0
    stale = yard_health(yard_store, on_date="2027-01-16")
    assert stale["status"] == "warn" and stale["stale_open_sessions"] == 1


def test_health_detects_planted_overlap(yard_store: Store) -> None:
    _seed(yard_store)
    box = yard_store.query_one("SELECT id FROM boxes WHERE name = 'B1'")
    assert box is not None
    with yard_store.transaction() as conn:
        conn.execute(
            "INSERT INTO box_assignments (box_id, horse_id, from_date, to_date,"
            " horse_isolation, status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, 8, '2027-01-10', '2027-01-20', 0, 'active',"
            " '2027-01-10T00:00:00Z', 'mallory', '2027-01-10T00:00:00Z', 'mallory')",
            (box["id"],),
        )
    health = yard_health(yard_store, on_date="2027-01-15")
    assert health["status"] == "error"
    violations = health["violations"]
    assert isinstance(violations, dict)
    assert violations["overlapping_assignments"] == 1
