"""Facility inspections: scheduling, results, raised work, cycle."""
from __future__ import annotations

import pytest
from tests.facility_fixtures import facility_setup

from hoofline import facilities
from hoofline.errors import ConflictError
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

