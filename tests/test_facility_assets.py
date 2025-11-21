"""Facility assets: creation, unsafe coupling, lifecycle, listing."""

from __future__ import annotations

import pytest
from tests.facility_fixtures import make_asset

from hoofline import facilities
from hoofline.errors import ConflictError, NotFoundError, ValidationError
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
