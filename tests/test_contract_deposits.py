"""Deposits: hold, itemized deduction, over-return conflict."""

import pytest

from hoofline.contract_deposits import (
    deduct_deposit,
    get_deposit,
    hold_deposit,
    list_deposits,
    return_deposit,
)
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store
from tests.livery_fixtures import draft, seed


def ref_of(store: Store) -> str:
    horse_ref, owner_ref, _ = seed(store)
    return str(draft(store, horse_ref, owner_ref)["ref"])


def test_hold_deduct_return(yard_store: Store) -> None:
    ref = ref_of(yard_store)
    deposit = hold_deposit(
        yard_store, actor="jo", ref=ref, amount_cents=100000, held_on="2026-01-01"
    )
    deposit_id = int(str(deposit["id"]))
    assert deposit["returnable_cents"] == 100000
    deducted = deduct_deposit(
        yard_store,
        actor="jo",
        deposit_id=deposit_id,
        code="DAMAGE",
        description="Broken rail",
        amount_cents=15000,
        deducted_on="2026-03-01",
    )
    assert deducted["deducted_cents"] == 15000
    assert deducted["returnable_cents"] == 85000
    with pytest.raises(ConflictError, match="return exceeds"):
        return_deposit(
            yard_store,
            actor="jo",
            deposit_id=deposit_id,
            amount_cents=85001,
            returned_on="2026-03-02",
        )
    part = return_deposit(
        yard_store, actor="jo", deposit_id=deposit_id, amount_cents=50000, returned_on="2026-03-02"
    )
    assert part["status"] == "part_returned"
    rest = return_deposit(
        yard_store, actor="jo", deposit_id=deposit_id, amount_cents=35000, returned_on="2026-03-03"
    )
    assert rest["status"] == "returned" and rest["returnable_cents"] == 0
    assert get_deposit(yard_store, deposit_id)["returned_cents"] == 85000
    page = list_deposits(yard_store, ref=ref, page=Page())
    assert page["held_cents"] == 100000 and page["returnable_cents"] == 0


def test_deposit_rejections(yard_store: Store) -> None:
    ref = ref_of(yard_store)
    with pytest.raises(ValidationError, match="positive"):
        hold_deposit(yard_store, actor="jo", ref=ref, amount_cents=0, held_on="2026-01-01")
    deposit = hold_deposit(yard_store, actor="jo", ref=ref, amount_cents=1000, held_on="2026-01-01")
    with pytest.raises(ConflictError, match="deduction exceeds"):
        deduct_deposit(
            yard_store,
            actor="jo",
            deposit_id=int(str(deposit["id"])),
            code="X",
            description="Too much",
            amount_cents=1001,
            deducted_on="2026-01-02",
        )
