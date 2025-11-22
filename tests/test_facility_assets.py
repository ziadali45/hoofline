"""Facility assets: creation, unsafe coupling, lifecycle, listing."""

from __future__ import annotations

import pytest
from tests.facility_fixtures import make_asset, make_work

from hoofline import facilities
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_add_asset_defaults_active(yard_store: Store) -> None:
    asset = make_asset(yard_store)
    assert str(asset["ref"]).startswith("AST-")
    assert asset["status"] == "active" and asset["condition"] == "good"
    assert asset["purchase_cents"] == 500_000
    assert asset["inspection_interval_days"] == 180
    assert asset["created_by"] == "jo"


def test_add_unsafe_asset_out_of_service_with_note(yard_store: Store) -> None:
    asset = make_asset(yard_store, condition="unsafe", status_note="rail snapped")
    assert asset["status"] == "out_of_service"
    assert asset["status_note"] == "rail snapped"
    with pytest.raises(ConflictError, match="unsafe asset requires a note"):
        make_asset(yard_store, name="Gate", condition="unsafe")
    with pytest.raises(ConflictError, match="note is only for unsafe"):
        make_asset(yard_store, name="Gate", status_note="spare note")


def test_add_asset_validation(yard_store: Store) -> None:
    with pytest.raises(ValidationError, match="kind must be one of"):
        make_asset(yard_store, kind="castle")
    with pytest.raises(ValidationError, match="purchase_cents must not be negative"):
        make_asset(yard_store, purchase_cents=-1)
    with pytest.raises(ValidationError, match="inspection_interval_days is below"):
        make_asset(yard_store, inspection_interval_days=0)
    with pytest.raises(ValidationError, match="installed_on must be an ISO date"):
        make_asset(yard_store, installed_on="15/01/2024")
    with pytest.raises(ValidationError, match="actor must not be blank"):
        make_asset(yard_store, actor="")
    with pytest.raises(NotFoundError, match="facility asset not found"):
        facilities.get_asset(yard_store, "AST-NOPE00")


def test_asset_status_and_condition_moves(yard_store: Store) -> None:
    ref = str(make_asset(yard_store)["ref"])
    held = facilities.set_asset_status(yard_store, actor="jo", ref=ref,
                                       status="maintenance")
    assert held["status"] == "maintenance"
    with pytest.raises(ConflictError, match="out_of_service asset requires a note"):
        facilities.set_asset_status(yard_store, actor="jo", ref=ref,
                                    status="out_of_service")
    unsafe = facilities.set_asset_condition(
        yard_store, actor="jo", ref=ref, condition="unsafe", note="post loose")
    assert unsafe["status"] == "out_of_service" and unsafe["status_note"] == "post loose"
    with pytest.raises(ConflictError, match="regrade the unsafe condition"):
        facilities.set_asset_status(yard_store, actor="jo", ref=ref, status="active")
    fixed = facilities.set_asset_condition(yard_store, actor="jo", ref=ref,
                                           condition="fair")
    assert fixed["status"] == "maintenance" and fixed["status_note"] is None
    back = facilities.set_asset_status(yard_store, actor="jo", ref=ref, status="active")
    assert back["status"] == "active"


def test_retire_blocked_by_live_work_and_terminal(yard_store: Store) -> None:
    ref = str(make_asset(yard_store)["ref"])
    work = make_work(yard_store, ref)
    with pytest.raises(ConflictError, match="live work or a scheduled inspection"):
        facilities.set_asset_status(yard_store, actor="jo", ref=ref, status="retired")
    facilities.cancel_work_order(yard_store, actor="jo", ref=str(work["ref"]),
                                 reason="deferred")
    retired = facilities.set_asset_status(yard_store, actor="jo", ref=ref,
                                          status="retired")
    assert retired["status"] == "retired"
    with pytest.raises(ConflictError, match="cannot move from retired"):
        facilities.set_asset_status(yard_store, actor="jo", ref=ref, status="active")
    with pytest.raises(ConflictError, match="condition is frozen"):
        facilities.set_asset_condition(yard_store, actor="jo", ref=ref, condition="good")


def test_list_assets_filters_and_sort(yard_store: Store) -> None:
    make_asset(yard_store)
    make_asset(yard_store, name="Arena surface", kind="surface", location="Arena",
               condition="fair")
    page = facilities.list_assets(yard_store, page=Page(limit=10), kind="surface")
    assert page["total"] == 1
    items = page["items"]
    assert isinstance(items, list) and items[0]["name"] == "Arena surface"
    by_location = facilities.list_assets(yard_store, page=Page(), location="Top field")
    assert by_location["total"] == 1
    with pytest.raises(ValidationError, match="sort must be one of"):
        facilities.list_assets(yard_store, page=Page(), sort="bogus")
