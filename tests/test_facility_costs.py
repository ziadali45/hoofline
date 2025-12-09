"""Facility costs: recording, link agreement, voiding, listing."""
from __future__ import annotations

import pytest
from tests.facility_fixtures import assign_work, facility_setup, make_asset

from hoofline import facilities
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _cost(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo", "asset_ref": refs["asset"], "work_ref": refs["work"],
        "contractor_ref": None, "kind": "materials", "amount_cents": 12_500,
        "incurred_on": "2026-01-21", "description": "rails and posts",
        "invoice_ref": "INV-9",
    }
    args.update(over)
    return facilities.add_cost(store, **args)  # type: ignore[arg-type]


def test_record_cost_inherits_work_contractor(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    assign_work(yard_store, refs)
    cost = _cost(yard_store, refs)
    assert str(cost["ref"]).startswith("CST-")
    assert cost["status"] == "recorded" and cost["amount_cents"] == 12_500
    assert cost["contractor_ref"] == refs["contractor"]
    work = facilities.get_work_order(yard_store, refs["work"])
    assert work["actual_cents"] == 12_500 and work["variance_cents"] == -27_500


def test_cost_link_mismatches_refused(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    other_asset = make_asset(yard_store, name="Arena", kind="surface",
                             location="Arena")
    with pytest.raises(ConflictError, match="different asset"):
        _cost(yard_store, refs, asset_ref=str(other_asset["ref"]))
    assign_work(yard_store, refs)
    other_contractor = facilities.add_contractor(
        yard_store, actor="jo", name="Other Co", trade="general", email=None,
        phone=None, hourly_cents=5000, insurance_expires_on="2027-01-01",
        license_no=None)
    with pytest.raises(ConflictError, match="contractor does not match"):
        _cost(yard_store, refs, contractor_ref=str(other_contractor["ref"]))
    with pytest.raises(ValidationError, match="amount_cents must be positive"):
        _cost(yard_store, refs, amount_cents=0)
    facilities.cancel_work_order(yard_store, actor="jo", ref=refs["work"],
                                 reason="deferred")
    with pytest.raises(ConflictError, match="cancelled work order takes no costs"):
        _cost(yard_store, refs)


def test_void_cost_excluded_from_actuals(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    assign_work(yard_store, refs)
    cost = _cost(yard_store, refs)
    _cost(yard_store, refs, kind="labour", amount_cents=50_000,
          description="crew day", invoice_ref="INV-10")
    work = facilities.get_work_order(yard_store, refs["work"])
    assert work["actual_cents"] == 62_500 and work["over_estimate"] is True
    voided = facilities.void_cost(yard_store, actor="jo", ref=str(cost["ref"]),
                                   reason="duplicate invoice")
    assert voided["status"] == "voided"
    assert voided["void_reason"] == "duplicate invoice"
    work = facilities.get_work_order(yard_store, refs["work"])
    assert work["actual_cents"] == 50_000
    with pytest.raises(ConflictError, match="cost is voided"):
        facilities.void_cost(yard_store, actor="jo", ref=str(cost["ref"]),
                             reason="again")


def test_list_costs_window_and_filters(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    _cost(yard_store, refs, work_ref=None)
    _cost(yard_store, refs, work_ref=None, incurred_on="2026-03-01",
          description="later hire", kind="hire")
    window = facilities.list_costs(yard_store, page=Page(),
                                   from_on="2026-01-01", to_on="2026-01-31")
    assert window["total"] == 1
    by_kind = facilities.list_costs(yard_store, page=Page(), kind="hire")
    assert by_kind["total"] == 1
    with pytest.raises(ValidationError, match="to_on must not precede from_on"):
        facilities.list_costs(yard_store, page=Page(),
                              from_on="2026-02-01", to_on="2026-01-01")
