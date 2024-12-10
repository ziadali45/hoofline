"""Livery contracts: creation rules, lifecycle, one-live rule."""

import pytest

from hoofline.contracts import (
    activate_contract,
    cancel_contract,
    create_contract,
    get_contract,
    list_contracts,
    resume_contract,
    suspend_contract,
    transition_contract,
)
from hoofline.records import Page
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horse_records import set_shares
from hoofline.horses import add_horse
from hoofline.store import Store
from tests.conftest import make_owner


def seed(store: Store) -> tuple[str, str, int]:
    """Active owner + resident horse owned 100% by that owner."""
    owner = make_owner(store)
    horse = add_horse(
        store,
        actor="jo",
        name="Bracken",
        breed="Cob",
        sex="gelding",
        birth_date="2018-04-01",
        colour="bay",
        height_cm=152,
        status="resident",
    )
    set_shares(store, str(horse["ref"]), actor="jo",
               shares=[(int(str(owner["id"])), 10000, True)])
    return str(horse["ref"]), str(owner["ref"]), int(str(owner["id"]))


def draft(store: Store, horse_ref: str, owner_ref: str, **over: object) -> dict:
    args: dict[str, object] = {
        "actor": "jo",
        "horse_ref": horse_ref,
        "owner_ref": owner_ref,
        "package": "full",
        "monthly_cents": 65000,
        "starts_on": "2026-01-01",
        "ends_on": None,
        "notice_days": 30,
    }
    args.update(over)
    return create_contract(store, **args)  # type: ignore[arg-type]


def test_create_draft_contract(yard_store: Store) -> None:
    horse_ref, owner_ref, _ = seed(yard_store)
    contract = draft(yard_store, horse_ref, owner_ref)
    assert str(contract["ref"]).startswith("CON-")
    assert contract["status"] == "draft"
    assert contract["billable"] is False
    assert contract["horse_ref"] == horse_ref
    assert contract["owner_ref"] == owner_ref
    assert get_contract(yard_store, str(contract["ref"]))["monthly_cents"] == 65000


def test_non_owner_contract_rejected(yard_store: Store) -> None:
    horse_ref, _, _ = seed(yard_store)
    stranger = make_owner(yard_store, name="Pat Vale")
    with pytest.raises(ConflictError, match="not a \\(co-\\)owner"):
        draft(yard_store, horse_ref, str(stranger["ref"]))


def test_unknown_horse_or_owner_not_found(yard_store: Store) -> None:
    horse_ref, owner_ref, _ = seed(yard_store)
    with pytest.raises(NotFoundError):
        draft(yard_store, "HRS-NOPE99", owner_ref)
    with pytest.raises(NotFoundError):
        draft(yard_store, horse_ref, "OWN-NOPE99")
    with pytest.raises(NotFoundError):
        get_contract(yard_store, "CON-NOPE99")


@pytest.mark.parametrize(
    "over",
    [
        {"monthly_cents": 0},
        {"monthly_cents": -100},
        {"monthly_cents": 10.5},
        {"package": "luxury"},
        {"ends_on": "2026-01-01"},
        {"ends_on": "2025-12-31"},
        {"notice_days": -1},
        {"notice_days": 366},
        {"starts_on": "01/01/2026"},
        {"actor": "  "},
    ],
)
def test_invalid_terms_rejected(yard_store: Store, over: dict) -> None:
    horse_ref, owner_ref, _ = seed(yard_store)
    with pytest.raises(ValidationError):
        draft(yard_store, horse_ref, owner_ref, **over)


def test_lifecycle_and_one_live_contract(yard_store: Store) -> None:
    horse_ref, owner_ref, _ = seed(yard_store)
    first = draft(yard_store, horse_ref, owner_ref)
    second = draft(yard_store, horse_ref, owner_ref, package="part")
    active = activate_contract(yard_store, actor="jo", ref=str(first["ref"]))
    assert active["status"] == "active" and active["billable"] is True
    with pytest.raises(ConflictError, match="already has a live contract"):
        activate_contract(yard_store, actor="jo", ref=str(second["ref"]))
    suspended = suspend_contract(
        yard_store, actor="jo", ref=str(first["ref"]), reason="owner travelling"
    )
    assert suspended["billable"] is False
    with pytest.raises(ConflictError, match="already has a live contract"):
        activate_contract(yard_store, actor="jo", ref=str(second["ref"]))
    assert resume_contract(yard_store, actor="jo", ref=str(first["ref"]))["billable"]
    with pytest.raises(ConflictError, match="active to cancelled"):
        cancel_contract(yard_store, actor="jo", ref=str(first["ref"]), reason="x")
    cancelled = cancel_contract(
        yard_store, actor="jo", ref=str(second["ref"]), reason="changed mind"
    )
    assert cancelled["status"] == "cancelled"
    with pytest.raises(ConflictError, match="cancelled to active"):
        activate_contract(yard_store, actor="jo", ref=str(second["ref"]))


def test_transition_guards_and_list(yard_store: Store) -> None:
    horse_ref, owner_ref, _ = seed(yard_store)
    contract = draft(yard_store, horse_ref, owner_ref)
    ref = str(contract["ref"])
    with pytest.raises(ValidationError, match="dedicated command"):
        transition_contract(yard_store, actor="jo", ref=ref, target="notice")
    with pytest.raises(ValidationError, match="reason is required"):
        transition_contract(yard_store, actor="jo", ref=ref, target="cancelled")
    page = list_contracts(yard_store, page=Page(limit=10), status="draft")
    assert page["total"] == 1 and page["items"][0]["ref"] == ref
    assert list_contracts(yard_store, page=Page(), package="grass")["total"] == 0
    with pytest.raises(ValidationError, match="sort must be one of"):
        list_contracts(yard_store, page=Page(), sort="owner_name")
