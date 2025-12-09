"""Facility reports: overdue, spend, metrics, health."""
from __future__ import annotations

import pytest
from tests.facility_fixtures import assign_work, facility_setup, make_contractor

from hoofline import facilities
from hoofline.errors import ValidationError
from hoofline.store import Store


def test_overdue_report_counts(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    facilities.schedule_inspection(
        yard_store, actor="jo", asset_ref=refs["asset"], kind="routine",
        scheduled_on="2026-01-10", inspector="Sam")
    make_contractor(yard_store, name="Expiring", email="soon@example.com",
                    insurance_expires_on="2026-02-20")
    report = facilities.overdue_report(yard_store, today="2026-02-02")
    assert report["work_overdue_count"] == 1
    assert report["inspections_overdue_count"] == 1
    assert report["unsafe_count"] == 0
    assert report["insurance_attention_count"] == 1


def test_spend_report_groups_and_voided(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    assign_work(yard_store, refs)
    facilities.add_cost(yard_store, actor="jo", asset_ref=refs["asset"],
                        work_ref=refs["work"], contractor_ref=None,
                        kind="materials", amount_cents=12_500,
                        incurred_on="2026-01-21", description="rails",
                        invoice_ref="INV-9")
    voided = facilities.add_cost(yard_store, actor="jo", asset_ref=refs["asset"],
                                 work_ref=None, contractor_ref=None,
                                 kind="permit", amount_cents=2_000,
                                 incurred_on="2026-01-22", description="permit",
                                 invoice_ref=None)
    facilities.void_cost(yard_store, actor="jo", ref=str(voided["ref"]),
                         reason="wrong asset")
    report = facilities.spend_report(yard_store, from_on="2026-01-01",
                                     to_on="2026-01-31")
    assert report["total_cents"] == 12_500 and report["cost_count"] == 1
    assert report["voided_cents"] == 2_000
    assert report["by_kind"] == {"materials": 12_500}
    by_contractor = report["by_contractor"]
    assert isinstance(by_contractor, list)
    assert by_contractor[0]["contractor_ref"] == refs["contractor"]
    with pytest.raises(ValidationError, match="to_on must not precede"):
        facilities.spend_report(yard_store, from_on="2026-02-01", to_on="2026-01-01")


def test_metrics_and_health_ok_then_warn(yard_store: Store) -> None:
    facility_setup(yard_store)
    metrics = facilities.facility_metrics(yard_store)
    assert metrics["assets_total"] == 1 and metrics["work_total"] == 1
    assert metrics["estimated_open_cents"] == 40_000
    assert metrics["assigned_suspended"] == 0
    healthy = facilities.facility_health(yard_store, today="2024-02-01")
    assert healthy["status"] == "ok"
    lapsed = facilities.facility_health(yard_store, today="2026-01-15")
    assert lapsed["status"] == "warn"
    assert "cycles lapsed" in str(lapsed["detail"])


def test_health_error_when_assigned_contractor_suspended(yard_store: Store) -> None:
    refs = facility_setup(yard_store)
    assign_work(yard_store, refs)
    facilities.set_contractor_status(yard_store, actor="jo",
                                     ref=refs["contractor"], status="suspended")
    metrics = facilities.facility_metrics(yard_store)
    assert metrics["assigned_suspended"] == 1
    health = facilities.facility_health(yard_store, today="2026-01-15")
    assert health["status"] == "error"
    assert "invariant violations" in str(health["detail"])
