"""Tack items: creation, ownership, lifecycle, condition, listing."""

from __future__ import annotations

import pytest
from tests.conftest import make_owner
from tests.tack_fixtures import make_item, tack_setup

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.store import Store


def test_add_yard_item_defaults_stored(yard_store: Store) -> None:
    item = make_item(yard_store)
    assert str(item["ref"]).startswith("TAC-")
    assert item["status"] == "stored"
    assert item["condition"] == "good"
    assert item["owner_ref"] is None
    assert item["purchase_cents"] == 120_000
    assert item["created_by"] == "jo"


def test_add_repair_condition_starts_in_repair(yard_store: Store) -> None:
    item = make_item(yard_store, condition="repair", kind="bridle", size=None)
    assert item["status"] == "repair"
    assert item["size"] is None


def test_add_owner_item_and_archived_owner_blocked(yard_store: Store) -> None:
    refs = tack_setup(yard_store)
    item = make_item(yard_store, owner_ref=refs["owner"])
    assert item["owner_ref"] == refs["owner"]
    archived = make_owner(yard_store, name="Old Owner", email="old@example.com")
    with yard_store.transaction() as conn:
        conn.execute("UPDATE owners SET status = 'archived' WHERE ref = ?", (archived["ref"],))
    with pytest.raises(ConflictError, match="archived owner"):
        make_item(yard_store, owner_ref=str(archived["ref"]))
    with pytest.raises(NotFoundError, match="owner not found"):
        make_item(yard_store, owner_ref="OWN-NOPE00")


def test_add_validation(yard_store: Store) -> None:
    with pytest.raises(ValidationError, match="kind must be one of"):
        make_item(yard_store, kind="helmet")
    with pytest.raises(ValidationError, match="condition must be one of"):
        make_item(yard_store, condition="shiny")
    with pytest.raises(ValidationError, match="purchase_cents must not be negative"):
        make_item(yard_store, purchase_cents=-1)
    with pytest.raises(ValidationError, match="purchased_on must be an ISO date"):
        make_item(yard_store, purchased_on="15/01/2024")
    with pytest.raises(ValidationError, match="name must not be blank"):
        make_item(yard_store, name=" ")
    with pytest.raises(ValidationError, match="actor must not be blank"):
        make_item(yard_store, actor="")
