"""Dated changes, pending apply, supersede, proration boundary."""

from datetime import date

import pytest

from hoofline.contract_changes import (
    apply_due_changes,
    change_contract,
    list_changes,
    prorate_monthly,
)
from hoofline.contract_charge import charge_for_period
from hoofline.contracts import activate_contract, get_contract, suspend_contract
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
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


def test_immediate_and_pending_change(yard_store: Store) -> None:
    ref = active(yard_store)
    applied = change_contract(
        yard_store,
        actor="jo",
        ref=ref,
        field="package",
        value="part",
        effective_on="2026-01-10",
        reason="owner request",
        today=TODAY,
    )
    assert applied["status"] == "applied"
    assert applied["old_value"] == "full" and applied["new_value"] == "part"
    assert get_contract(yard_store, ref)["package"] == "part"
    pending = change_contract(
        yard_store,
        actor="jo",
        ref=ref,
        field="monthly_cents",
        value="70000",
        effective_on="2026-02-01",
        reason="annual rise",
        today=TODAY,
    )
    assert pending["status"] == "pending"
    assert get_contract(yard_store, ref)["monthly_cents"] == 65000
    result = apply_due_changes(yard_store, actor="jo", as_of="2026-02-01")
    assert result["applied_count"] == 1
    assert get_contract(yard_store, ref)["monthly_cents"] == 70000
    again = apply_due_changes(yard_store, actor="jo", as_of="2026-02-01")
    assert again["applied_count"] == 0
    assert list_changes(yard_store, ref=ref, page=Page())["total"] == 2


def test_supersede_and_charge_boundary(yard_store: Store) -> None:
    ref = active(yard_store)
    change_contract(
        yard_store,
        actor="jo",
        ref=ref,
        field="monthly_cents",
        value="70000",
        effective_on="2026-01-16",
        reason="rise",
        today=TODAY,
    )
    change_contract(
        yard_store,
        actor="jo",
        ref=ref,
        field="monthly_cents",
        value="72000",
        effective_on="2026-01-16",
        reason="corrected rise",
        today=TODAY,
    )
    history = list_changes(yard_store, ref=ref, page=Page(), sort="id")
    assert [item["status"] for item in history["items"]] == ["superseded", "pending"]
    charge = charge_for_period(
        yard_store, ref=ref, period_start="2026-01-01", period_end="2026-02-01"
    )
    # 15 days at 65000 + 16 days at 72000, January has 31 days.
    assert [seg["days"] for seg in charge["segments"]] == [15, 16]
    assert charge["total_cents"] == prorate_monthly(65000, 15, 31) + prorate_monthly(72000, 16, 31)
    suspend_contract(yard_store, actor="jo", ref=ref, reason="away")
    with pytest.raises(ConflictError, match="not billable"):
        charge_for_period(yard_store, ref=ref, period_start="2026-01-01", period_end="2026-02-01")
    with pytest.raises(ValidationError, match="already"):
        change_contract(
            yard_store,
            actor="jo",
            ref=ref,
            field="package",
            value="full",
            effective_on="2026-01-10",
            reason="noop",
            today=TODAY,
        )
