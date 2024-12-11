"""Dated changes, pending apply, supersede, proration boundary."""

from datetime import date

import pytest

from hoofline.contract_changes import prorate_monthly
from hoofline.contracts import activate_contract
from hoofline.errors import ValidationError
from hoofline.store import Store
from tests.livery_fixtures import draft, seed

TODAY = date(2026, 1, 10)


def active(store: Store) -> str:
    horse_ref, owner_ref, _ = seed(store)
    contract = draft(store, horse_ref, owner_ref)
    activate_contract(store, actor="jo", ref=str(contract["ref"]))
    return str(contract["ref"])


def test_prorate_half_up() -> None:
    assert prorate_monthly(31000, 31, 31) == 31000
    assert prorate_monthly(31000, 15, 31) == 15000
    assert prorate_monthly(100, 1, 28) == 4  # 3.57 -> 4
    assert prorate_monthly(14, 1, 28) == 1  # exactly 0.5 -> up
    with pytest.raises(ValidationError):
        prorate_monthly(100, 30, 28)
