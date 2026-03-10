"""Scoped portal views: one owner's data, never another's."""

from __future__ import annotations

import pytest
from tests.portal_fixtures import STAMP, make_token, portal_setup

from hoofline import portal
from hoofline.errors import PermissionDeniedError, ValidationError
from hoofline.store import Store


def test_profile_and_horses_views_are_scoped(yard_store: Store) -> None:
    setup = portal_setup(yard_store)
    raw = str(setup["raw"])
    profile = portal.portal_view(yard_store, raw, scope="profile", at=STAMP)
    assert profile["owner_ref"] == setup["sam"]["ref"]  # type: ignore[index]
    assert profile["owner"]["display_name"] == "Sam Reed"  # type: ignore[index]
    assert "Ana" not in str(profile)
    horses = portal.portal_view(yard_store, raw, scope="horses", at=STAMP)
    assert [horse["name"] for horse in horses["horses"]] == ["Amber"]  # type: ignore[union-attr]
    assert horses["horses"][0]["share_bp"] == 10000  # type: ignore[index]
    assert horses["horses"][0]["is_primary"] is True  # type: ignore[index]
    assert (horses["horse_count"], horses["resident_count"]) == (1, 1)


def test_invoice_and_contract_views_money_cents(yard_store: Store) -> None:
    setup = portal_setup(yard_store)
    raw = str(setup["raw"])
    invoices = portal.portal_view(yard_store, raw, scope="invoices", at=STAMP)
    assert [row["ref"] for row in invoices["invoices"]] == ["INV-SAM001"]  # type: ignore[union-attr]
    assert invoices["outstanding_cents"] == 10000  # 12000 - 2000 paid, draft hidden
    assert invoices["overdue_count"] == 0
    contracts = portal.portal_view(yard_store, raw, scope="contracts", at=STAMP)
    assert contracts["contract_count"] == 1
    assert contracts["contracts"][0]["horse_name"] == "Amber"  # type: ignore[index]
    assert contracts["monthly_live_cents"] == 90000


def test_view_requires_its_scope(yard_store: Store) -> None:
    setup = portal_setup(yard_store)
    limited = make_token(yard_store, setup["sam"], scopes=("profile",))  # type: ignore[arg-type]
    portal.portal_view(yard_store, str(limited["token"]), scope="profile", at=STAMP)
    with pytest.raises(PermissionDeniedError) as denied:
        portal.portal_view(yard_store, str(limited["token"]), scope="invoices", at=STAMP)
    assert denied.value.detail == "missing_scope"
    with pytest.raises(ValidationError):
        portal.portal_view(yard_store, str(limited["token"]), scope="admin", at=STAMP)
    denied_rows = yard_store.query(
        "SELECT scope, reason FROM portal_access_log WHERE result = 'denied'"
    )
    assert denied_rows == [{"scope": "invoices", "reason": "missing_scope"}]
