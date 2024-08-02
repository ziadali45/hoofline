"""Livery contracts: creation rules, lifecycle, one-live rule."""

import pytest

from hoofline.contracts import create_contract, get_contract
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
