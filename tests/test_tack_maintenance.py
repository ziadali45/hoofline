"""Tack maintenance and checks: fit due, repair completion, fail."""

from __future__ import annotations

import pytest
from tests.tack_fixtures import make_item, tack_setup

from hoofline import tack_assignments, tack_items, tack_maintenance
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store

maintain = tack_maintenance.record_maintenance


def test_fit_check_schedules_180_days(yard_store: Store) -> None:
    ref = str(make_item(yard_store)["ref"])
    record = maintain(
        yard_store, actor="jo", ref=ref, kind="fit_check", on="2026-01-01", cost_cents=7500
    )
    assert record["next_due_on"] == "2026-06-30"
    assert record["cost_cents"] == 7500
    with yard_store.transaction() as conn:
        item = tack_maintenance.fetch_ref(conn, "tack item", ref)
        assert tack_maintenance.next_fit_due(conn, item) == "2026-06-30"


def test_fit_check_saddle_only_and_clean_has_no_due(yard_store: Store) -> None:
    bridle = str(make_item(yard_store, kind="bridle", name="Flash bridle")["ref"])
    with pytest.raises(ConflictError, match="fit checks are for saddles"):
        maintain(
            yard_store, actor="jo", ref=bridle, kind="fit_check", on="2026-01-01", cost_cents=0
        )
    clean = maintain(
        yard_store,
        actor="jo",
        ref=bridle,
        kind="clean",
        on="2026-01-02",
        cost_cents=500,
        note="soap and oil",
    )
    assert clean["next_due_on"] is None and clean["note"] == "soap and oil"


def test_repair_maintenance_completes_repair(yard_store: Store) -> None:
    ref = str(make_item(yard_store, condition="repair")["ref"])
    maintain(
        yard_store,
        actor="jo",
        ref=ref,
        kind="repair",
        on="2026-01-05",
        cost_cents=12000,
        note="new girth straps",
    )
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


def test_check_pass_changes_no_state(yard_store: Store) -> None:
    ref = str(make_item(yard_store)["ref"])
    check = tack_maintenance.record_check(
        yard_store,
        actor="jo",
        ref=ref,
        result="pass",
        at="2026-01-10T09:00:00Z",
        notes="stitching sound",
    )
    assert check["result"] == "pass" and check["actor"] == "jo"
    item = tack_items.get_item(yard_store, ref)
    assert item["status"] == "stored" and item["condition"] == "good"


def test_check_fail_while_assigned_ends_assignment(yard_store: Store) -> None:
    refs, ref = tack_setup(yard_store), str(make_item(yard_store)["ref"])
    tack_assignments.assign_item(yard_store, actor="jo", ref=ref,
                                 horse_ref=refs["horse"], from_date="2026-01-01")
    tack_maintenance.record_check(yard_store, actor="jo", ref=ref, result="fail",
                                  at="2026-01-12T09:00:00Z", notes="cracked tree")
    item = tack_items.get_item(yard_store, ref)
    assert item["status"] == "repair" and item["condition"] == "repair"
    assert tack_assignments.current_assignment(yard_store, ref) is None
    history = tack_assignments.list_assignments(yard_store, page=Page(limit=5, offset=0),
                                                item_ref=ref)
    assert history["items"][0]["to_date"] == "2026-01-12"  # type: ignore[index]


def test_check_fail_stored_and_terminal_block(yard_store: Store) -> None:
    ref = str(make_item(yard_store)["ref"])
    tack_maintenance.record_check(yard_store, actor="jo", ref=ref, result="fail",
                                  at="2026-01-12T09:00:00Z")
    assert tack_items.get_item(yard_store, ref)["status"] == "repair"
    lost = str(make_item(yard_store, name="Lost rug", kind="rug")["ref"])
    tack_items.set_status(yard_store, actor="jo", ref=lost, status="lost", note="gone")
    with pytest.raises(ConflictError, match="lost item takes no checks"):
        tack_maintenance.record_check(yard_store, actor="jo", ref=lost, result="pass")
    with pytest.raises(ValidationError, match="result must be one of"):
        tack_maintenance.record_check(yard_store, actor="jo", ref=ref, result="maybe")


def test_list_checks_filters_and_last(yard_store: Store) -> None:
    ref = str(make_item(yard_store)["ref"])
    for result, at in (("pass", "2026-01-01T09:00:00Z"), ("pass", "2026-02-01T09:00:00Z")):
        tack_maintenance.record_check(yard_store, actor="jo", ref=ref, result=result, at=at)
    page = tack_maintenance.list_checks(yard_store, page=Page(limit=5, offset=0),
                                        item_ref=ref, result="pass")
    assert page["total"] == 2
    with yard_store.transaction() as conn:
        item = tack_maintenance.fetch_ref(conn, "tack item", ref)
        assert tack_maintenance.last_check(conn, item["id"])["at"] == "2026-02-01T09:00:00Z"  # type: ignore[index]
