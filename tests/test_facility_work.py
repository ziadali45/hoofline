"""Facility work orders: assignment gates and lifecycle."""
from __future__ import annotations

import pytest
from tests.facility_fixtures import facility_setup, make_contractor

from hoofline import facilities
from hoofline.errors import ConflictError, ValidationError
from hoofline.store import Store


def test_raise_work_defaults_open(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    work = facilities.get_work_order(yard_store, refs["work"], today="2026-02-02")
    assert work["status"] == "open" and work["asset_ref"] == refs["asset"]
    assert work["contractor_ref"] is None and work["actual_cents"] == 0
    assert work["overdue"] is True and work["over_estimate"] is False


def test_assign_requires_insured_active_contractor(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    lapsed = make_contractor(yard_store, name="Lapsed", email="lapsed@example.com",
                             insurance_expires_on="2026-01-10")
    with pytest.raises(ConflictError, match="insurance does not cover"):
        facilities.assign_work_order(yard_store, actor="jo", ref=refs["work"],
                                     contractor_ref=str(lapsed["ref"]),
                                     scheduled_on="2026-01-20")
    uninsured = make_contractor(yard_store, name="No Cover", email=None,
                                insurance_expires_on=None)
    with pytest.raises(ConflictError, match="insurance does not cover"):
        facilities.assign_work_order(yard_store, actor="jo", ref=refs["work"],
                                     contractor_ref=str(uninsured["ref"]),
                                     scheduled_on="2026-01-20")
    facilities.set_contractor_status(yard_store, actor="jo", ref=refs["contractor"],
                                     status="suspended")
    with pytest.raises(ConflictError, match="suspended contractor cannot take work"):
        facilities.assign_work_order(yard_store, actor="jo", ref=refs["work"],
                                     contractor_ref=refs["contractor"],
                                     scheduled_on="2026-01-20")
    with pytest.raises(ValidationError, match="scheduled_on must not follow due_on"):
        facilities.assign_work_order(yard_store, actor="jo", ref=refs["work"],
                                     contractor_ref=str(lapsed["ref"]),
                                     scheduled_on="2026-02-02")


def test_work_lifecycle_parks_and_releases_asset(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    assigned = facilities.assign_work_order(
        yard_store, actor="jo", ref=refs["work"], contractor_ref=refs["contractor"],
        scheduled_on="2026-01-20")
    assert assigned["status"] == "scheduled"
    assert assigned["insurance_covers_due"] is True
    started = facilities.start_work_order(yard_store, actor="jo", ref=refs["work"],
                                          at="2026-01-20T09:00:00Z")
    assert started["started_at"] == "2026-01-20T09:00:00Z"
    assert facilities.get_asset(yard_store, refs["asset"])["status"] == "maintenance"
    held = facilities.hold_work_order(yard_store, actor="jo", ref=refs["work"],
                                      reason="waiting on rails")
    assert held["status"] == "on_hold"
    with pytest.raises(ConflictError, match="cannot move from on_hold to completed"):
        facilities.complete_work_order(yard_store, actor="jo", ref=refs["work"],
                                       note="done")
    resumed = facilities.start_work_order(yard_store, actor="jo", ref=refs["work"],
                                          at="2026-01-22T09:00:00Z")
    assert resumed["started_at"] == "2026-01-20T09:00:00Z"
    done = facilities.complete_work_order(yard_store, actor="jo", ref=refs["work"],
                                          note="rails replaced",
                                          at="2026-01-22T15:00:00Z")
    assert done["status"] == "completed" and done["completion_note"] == "rails replaced"
    assert facilities.get_asset(yard_store, refs["asset"])["status"] == "active"
    with pytest.raises(ConflictError, match="cannot move from completed"):
        facilities.cancel_work_order(yard_store, actor="jo", ref=refs["work"],
                                     reason="too late")


def test_unassign_and_cancel_release(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    facilities.assign_work_order(yard_store, actor="jo", ref=refs["work"],
                                 contractor_ref=refs["contractor"],
                                 scheduled_on="2026-01-20")
    opened = facilities.unassign_work_order(yard_store, actor="jo", ref=refs["work"])
    assert opened["status"] == "open" and opened["contractor_ref"] is None
    assert opened["scheduled_on"] is None
    cancelled = facilities.cancel_work_order(yard_store, actor="jo", ref=refs["work"],
                                             reason="no longer needed")
    assert cancelled["status"] == "cancelled"
    assert cancelled["cancel_reason"] == "no longer needed"
