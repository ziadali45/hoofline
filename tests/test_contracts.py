"""Livery contracts: creation rules, lifecycle, one-live rule."""

from hoofline.contracts import create_contract, get_contract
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
