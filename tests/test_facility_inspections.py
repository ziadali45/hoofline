"""Facility inspections: scheduling, results, raised work, cycle."""
from __future__ import annotations

import pytest
from tests.facility_fixtures import facility_setup

from hoofline import facilities
from hoofline.errors import ConflictError, ValidationError
from hoofline.store import Store


def _schedule(store: Store, asset_ref: str, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo", "asset_ref": asset_ref, "kind": "routine",
        "scheduled_on": "2026-01-10", "inspector": "Sam Inspector",
    }
    args.update(over)
    return facilities.schedule_inspection(store, **args)  # type: ignore[arg-type]


def test_schedule_one_live_per_asset_kind(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    inspection = _schedule(yard_store, refs["asset"])
    assert str(inspection["ref"]).startswith("INSP-")
    assert inspection["status"] == "scheduled"
    with pytest.raises(ConflictError, match="live inspection of this kind"):
        _schedule(yard_store, refs["asset"], scheduled_on="2026-02-10")
    safety = _schedule(yard_store, refs["asset"], kind="safety")
    assert safety["kind"] == "safety"
    overdue = facilities.get_inspection(yard_store, str(inspection["ref"]),
                                        today="2026-01-15")
    assert overdue["overdue"] is True and overdue["days_overdue"] == 5


def test_complete_pass_schedules_next_due(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    inspection = _schedule(yard_store, refs["asset"])
    done = facilities.complete_inspection(
        yard_store, actor="jo", ref=str(inspection["ref"]), result="pass",
        completed_on="2026-01-10", findings=None)
    assert done["status"] == "completed" and done["result"] == "pass"
    assert done["next_due_on"] == "2026-07-09"  # 180 days after completion
    with pytest.raises(ConflictError, match="inspection is completed"):
        facilities.complete_inspection(
            yard_store, actor="jo", ref=str(inspection["ref"]), result="pass",
            completed_on="2026-01-11", findings=None)



def test_complete_advisory_requires_findings_and_downgrades(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    inspection = _schedule(yard_store, refs["asset"])
    with pytest.raises(ConflictError, match="advisory inspection requires findings"):
        facilities.complete_inspection(
            yard_store, actor="jo", ref=str(inspection["ref"]), result="advisory",
            completed_on="2026-01-10", findings=None)
    done = facilities.complete_inspection(
        yard_store, actor="jo", ref=str(inspection["ref"]), result="advisory",
        completed_on="2026-01-10", findings="posts weathering")
    assert done["next_due_on"] == "2026-07-09"
    assert facilities.get_asset(yard_store, refs["asset"])["condition"] == "fair"
    with pytest.raises(ValidationError, match="only a failed inspection raises work"):
        other = _schedule(yard_store, refs["asset"], kind="insurance")
        facilities.complete_inspection(
            yard_store, actor="jo", ref=str(other["ref"]), result="pass",
            completed_on="2026-01-12", findings=None, raise_work=True)


def test_failed_safety_inspection_raises_urgent_work(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    inspection = _schedule(yard_store, refs["asset"], kind="safety")
    done = facilities.complete_inspection(
        yard_store, actor="jo", ref=str(inspection["ref"]), result="fail",
        completed_on="2026-01-10", findings="gate latch broken",
        raise_work=True, estimated_cents=25_000)
    assert done["next_due_on"] is None
    assert str(done["work_order_ref"]).startswith("WOR-")
    asset = facilities.get_asset(yard_store, refs["asset"])
    assert asset["condition"] == "unsafe" and asset["status"] == "out_of_service"
    work = facilities.get_work_order(yard_store, str(done["work_order_ref"]))
    assert work["priority"] == "urgent" and work["due_on"] == "2026-01-17"
    assert work["estimated_cents"] == 25_000 and work["status"] == "open"
