"""Shared livery test seed: active owner, resident horse, draft."""

from tests.conftest import make_owner

from hoofline.contracts import create_contract
from hoofline.horse_records import set_shares
from hoofline.horses import add_horse
from hoofline.store import Store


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
    set_shares(store, str(horse["ref"]), actor="jo", shares=[(int(str(owner["id"])), 10000, True)])
    return str(horse["ref"]), str(owner["ref"]), int(str(owner["id"]))


def draft(store: Store, horse_ref: str, owner_ref: str, **over: object) -> dict:
    """A draft full-livery contract, overriding fields as needed."""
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
