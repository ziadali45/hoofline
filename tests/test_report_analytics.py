"""Occupancy and revenue analytics on seeded data with known totals."""

import pytest

from hoofline.errors import ValidationError
from hoofline.report_analytics import occupancy, revenue
from hoofline.store import Store
from report_fixtures import seed_boxes, seed_invoice, seed_owner_horse

JAN = {"period_start": "2027-01-01", "period_end": "2027-02-01"}


def test_occupancy_box_days_and_barn_grouping(yard_store: Store) -> None:
    seed_boxes(yard_store)
    result = occupancy(yard_store, **JAN)
    kpis = result["kpis"]
    assert isinstance(kpis, list)
    assert (kpis[0]["numerator"], kpis[0]["denominator"], kpis[0]["value_bp"]) == (41, 93, 4409)
    by_barn = occupancy(yard_store, **JAN, params={"group_by": "barn"})
    rows = by_barn["rows"]
    assert isinstance(rows, list)
    north, south = rows
    assert (north["group_key"], north["numerator"], north["denominator"]) == ("North", 10, 62)
    assert (north["value_bp"], south["group_key"], south["value_bp"]) == (1613, "South", 10000)


def test_occupancy_empty_yard_has_no_fabricated_percent(yard_store: Store) -> None:
    result = occupancy(yard_store, **JAN)
    kpis = result["kpis"]
    assert isinstance(kpis, list) and kpis[0]["value_bp"] is None
    with pytest.raises(ValidationError, match="group_by not supported"):
        occupancy(yard_store, **JAN, params={"group_by": "owner"})


def test_revenue_by_month_excludes_drafts_and_outside_period(yard_store: Store) -> None:
    owner_id, _ = seed_owner_horse(yard_store)
    seed_invoice(yard_store, owner_id, "INV-A", issued="2027-01-05", due="2027-01-19",
                 total=100000)
    seed_invoice(yard_store, owner_id, "INV-B", issued="2027-01-20", due="2027-02-03",
                 total=25000, paid=25000, status="paid")
    seed_invoice(yard_store, owner_id, "INV-C", issued="2027-02-02", due="2027-02-16",
                 total=50000)
    seed_invoice(yard_store, owner_id, "INV-D", issued="2027-01-10", due="2027-01-24",
                 total=99900, status="draft")
    result = revenue(yard_store, **JAN, params={"group_by": "month"})
    assert result["total_cents"] == 125000
    rows = result["rows"]
    assert isinstance(rows, list) and len(rows) == 1
    assert rows[0]["group_key"] == "2027-01" and rows[0]["count"] == 2
    detail = rows[0]["detail"]
    assert isinstance(detail, dict) and detail["invoices"] == 2
    by_code = revenue(yard_store, period_start="2027-01-01", period_end="2027-03-01",
                      params={"group_by": "code"})
    assert by_code["total_cents"] == 175000
