"""Yard report: occupancy arithmetic, metrics, health invariants."""

from hoofline.boxes import add_box, assign_box, set_box_status
from hoofline.paddocks import add_paddock
from hoofline.store import Store
from hoofline.turnout import add_horse, create_group
from hoofline.turnout_sessions import turnout_out
from hoofline.yard_report import occupancy, yard_health, yard_metrics


def _seed(store: Store) -> None:
    first = add_box(store, actor="sam", barn="North", name="B1",
                    size_m2_x10=144, kind="standard")
    add_box(store, actor="sam", barn="North", name="B2",
            size_m2_x10=144, kind="standard")
    third = add_box(store, actor="sam", barn="North", name="B3",
                    size_m2_x10=144, kind="standard")
    set_box_status(store, actor="sam", box_id=int(str(third["id"])),
                   target="maintenance", on_date="2027-01-01")
    assign_box(store, actor="sam", box_id=int(str(first["id"])), horse_id=7,
               from_date="2027-01-01", to_date="2027-02-01")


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
