"""Notice period, waiver, and ending rules."""

from datetime import date

import pytest
from hoofline.contract_lifecycle import end_contract, give_notice
from hoofline.contracts import activate_contract
from hoofline.errors import ConflictError, ValidationError
from hoofline.store import Store
from tests.livery_fixtures import draft, seed

TODAY = date(2026, 2, 1)


def active(store: Store) -> str:
    horse_ref, owner_ref, _ = seed(store)
    contract = draft(store, horse_ref, owner_ref)
    activate_contract(store, actor="jo", ref=str(contract["ref"]))
    return str(contract["ref"])


def test_notice_inside_period_conflicts(yard_store: Store) -> None:
    ref = active(yard_store)
    with pytest.raises(ConflictError, match="inside the notice period"):
        give_notice(yard_store, actor="jo", ref=ref,
                    termination_on="2026-02-15", today=TODAY)
    view = give_notice(yard_store, actor="jo", ref=ref,
                       termination_on="2026-03-03", today=TODAY)
    assert view["status"] == "notice" and view["billable"] is True
    assert view["notice_given_on"] == "2026-02-01"
    assert view["termination_on"] == "2026-03-03"
    assert view["notice_waived"] is False


def test_notice_waiver_needs_reason(yard_store: Store) -> None:
    ref = active(yard_store)
    with pytest.raises(ValidationError, match="waiving notice requires"):
        give_notice(yard_store, actor="jo", ref=ref, termination_on="2026-02-10",
                    waive_notice=True, today=TODAY)
    view = give_notice(yard_store, actor="jo", ref=ref, termination_on="2026-02-10",
                       waive_notice=True, reason="horse sold", today=TODAY)
    assert view["notice_waived"] is True


def test_end_only_on_or_after_termination(yard_store: Store) -> None:
    ref = active(yard_store)
    with pytest.raises(ConflictError, match="active to ended"):
        end_contract(yard_store, actor="jo", ref=ref,
                     ended_on="2026-03-03", today=date(2026, 3, 3))
    give_notice(yard_store, actor="jo", ref=ref,
                termination_on="2026-03-03", today=TODAY)
    with pytest.raises(ConflictError, match="before its termination"):
        end_contract(yard_store, actor="jo", ref=ref,
                     ended_on="2026-03-01", today=date(2026, 3, 3))
    view = end_contract(yard_store, actor="jo", ref=ref,
                        ended_on="2026-03-03", today=date(2026, 3, 3))
    assert view["status"] == "ended" and view["billable"] is False
    with pytest.raises(ValidationError, match="future"):
        end_contract(yard_store, actor="jo", ref=ref,
                     ended_on="2027-01-01", today=TODAY)
