"""Tack maintenance and checks: fit due, repair completion, fail."""

from __future__ import annotations

import pytest
from tests.tack_fixtures import make_item

from hoofline import tack_items, tack_maintenance
from hoofline.errors import ConflictError, ValidationError
from hoofline.store import Store

maintain = tack_maintenance.record_maintenance


def test_fit_check_schedules_180_days(yard_store: Store) -> None:
    ref = str(make_item(yard_store)["ref"])
    record = maintain(yard_store, actor="jo", ref=ref, kind="fit_check",
                      on="2026-01-01", cost_cents=7500)
    assert record["next_due_on"] == "2026-06-30"
    assert record["cost_cents"] == 7500
    with yard_store.transaction() as conn:
        item = tack_maintenance.fetch_ref(conn, "tack item", ref)
        assert tack_maintenance.next_fit_due(conn, item) == "2026-06-30"


def test_fit_check_saddle_only_and_clean_has_no_due(yard_store: Store) -> None:
    bridle = str(make_item(yard_store, kind="bridle", name="Flash bridle")["ref"])
    with pytest.raises(ConflictError, match="fit checks are for saddles"):
        maintain(yard_store, actor="jo", ref=bridle, kind="fit_check",
                 on="2026-01-01", cost_cents=0)
    clean = maintain(yard_store, actor="jo", ref=bridle, kind="clean",
                     on="2026-01-02", cost_cents=500, note="soap and oil")
    assert clean["next_due_on"] is None and clean["note"] == "soap and oil"


def test_repair_maintenance_completes_repair(yard_store: Store) -> None:
    ref = str(make_item(yard_store, condition="repair")["ref"])
    maintain(yard_store, actor="jo", ref=ref, kind="repair", on="2026-01-05",
             cost_cents=12000, note="new girth straps")
    item = tack_items.get_item(yard_store, ref)
    assert item["status"] == "stored" and item["condition"] == "worn"


def test_maintenance_validation_and_terminal(yard_store: Store) -> None:
    ref = str(make_item(yard_store)["ref"])
    with pytest.raises(ValidationError, match="kind must be one of"):
        maintain(yard_store, actor="jo", ref=ref, kind="polish", on="2026-01-01", cost_cents=0)
    with pytest.raises(ValidationError, match="cost_cents must not be negative"):
        maintain(yard_store, actor="jo", ref=ref, kind="clean", on="2026-01-01", cost_cents=-5)
    tack_items.set_status(yard_store, actor="jo", ref=ref, status="retired")
    with pytest.raises(ConflictError, match="retired item takes no maintenance"):
        maintain(yard_store, actor="jo", ref=ref, kind="clean", on="2026-01-02", cost_cents=0)
