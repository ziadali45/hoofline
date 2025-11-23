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
