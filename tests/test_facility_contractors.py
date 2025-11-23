"""Facility contractors: creation, email uniqueness, lifecycle."""
from __future__ import annotations

import pytest
from tests.facility_fixtures import facility_setup, make_contractor

from hoofline import facilities
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_add_contractor_defaults_active(yard_store: Store) -> None:
    contractor = make_contractor(yard_store)
    assert str(contractor["ref"]).startswith("CTR-")
    assert contractor["status"] == "active" and contractor["hourly_cents"] == 8500
    assert contractor["insurance_expires_on"] == "2027-12-31"


def test_contractor_email_unique_and_validated(yard_store: Store) -> None:
    make_contractor(yard_store)
    with pytest.raises(ConflictError, match="email already exists"):
        make_contractor(yard_store, name="Copy Co")
    with pytest.raises(ValidationError, match="email must be a valid email"):
        make_contractor(yard_store, name="Bad", email="not-an-email")
    with pytest.raises(ValidationError, match="phone must be"):
        make_contractor(yard_store, name="Bad", email=None, phone="5551234")
    with pytest.raises(ValidationError, match="trade must be one of"):
        make_contractor(yard_store, name="Bad", email=None, trade="magic")


def test_contractor_status_insurance_and_archive_guard(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    facilities.assign_work_order(yard_store, actor="jo", ref=refs["work"],
                                 contractor_ref=refs["contractor"],
                                 scheduled_on="2026-01-20")
    with pytest.raises(ConflictError, match="live assigned work"):
        facilities.set_contractor_status(yard_store, actor="jo",
                                         ref=refs["contractor"], status="archived")
    suspended = facilities.set_contractor_status(
        yard_store, actor="jo", ref=refs["contractor"], status="suspended")
    assert suspended["status"] == "suspended"
    renewed = facilities.set_contractor_insurance(
        yard_store, actor="jo", ref=refs["contractor"],
        insurance_expires_on="2028-06-30", license_no="LIC-2")
    assert renewed["insurance_expires_on"] == "2028-06-30"
    facilities.cancel_work_order(yard_store, actor="jo", ref=refs["work"],
                                 reason="deferred")
    archived = facilities.set_contractor_status(
        yard_store, actor="jo", ref=refs["contractor"], status="archived")
    assert archived["status"] == "archived"
    with pytest.raises(ConflictError, match="archived contractor is frozen"):
        facilities.set_contractor_insurance(
            yard_store, actor="jo", ref=refs["contractor"],
            insurance_expires_on="2029-01-01", license_no=None)



def test_list_contractors_insured_on(yard_store: Store) -> None:
    make_contractor(yard_store)
    make_contractor(yard_store, name="Lapsed Co", email="lapsed@example.com",
                    insurance_expires_on="2025-01-01")
    insured = facilities.list_contractors(yard_store, page=Page(),
                                          insured_on="2026-01-01")
    assert insured["total"] == 1
    all_rows = facilities.list_contractors(yard_store, page=Page(), trade="fencing")
    assert all_rows["total"] == 2
