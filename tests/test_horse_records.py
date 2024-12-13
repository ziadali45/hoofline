"""Ownership shares and passports: sums, primaries, uniqueness."""

import pytest

from conftest import seed_refs
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horse_queries import show_horse
from hoofline.horse_records import get_passport, set_passport, set_shares, validate_shares
from hoofline.store import Store
from test_horses import TODAY, make


@pytest.fixture(autouse=True)
def _seed_owners(yard_store: Store) -> None:
    seed_refs(yard_store, owners=(11, 12, 13))


def test_set_shares_split_and_replace(yard_store: Store) -> None:
    horse = make(yard_store)
    ref = str(horse["ref"])
    owners = set_shares(yard_store, ref, actor="mgr", shares=[(11, 6000, True), (12, 4000, False)])
    assert owners == [
        {"owner_id": 11, "share_bp": 6000, "is_primary": 1},
        {"owner_id": 12, "share_bp": 4000, "is_primary": 0},
    ]
    replaced = set_shares(yard_store, ref, actor="mgr", shares=[(13, 10000, True)])
    assert replaced == [{"owner_id": 13, "share_bp": 10000, "is_primary": 1}]
    assert show_horse(yard_store, ref, today=TODAY)["owners"] == replaced
    actions = [
        row["action"] for row in yard_store.query("SELECT action FROM audit_log ORDER BY id")
    ]
    assert actions.count("horse.owners.set") == 2


@pytest.mark.parametrize(
    ("shares", "match"),
    [
        ([], "empty"),
        ([(11, 9999, True)], "10000"),
        ([(11, 6000, True), (12, 4001, False)], "10000"),
        ([(11, 10000, False)], "primary"),
        ([(11, 5000, True), (12, 5000, True)], "primary"),
        ([(11, 5000, True), (11, 5000, False)], "duplicate"),
        ([(0, 10000, True)], "owner_id"),
        ([(11, 0, True), (12, 10000, False)], "share_bp"),
        ([(11, 10001, True)], "share_bp"),
    ],
)
def test_validate_shares_rejects(shares: list, match: str) -> None:  # type: ignore[type-arg]
    with pytest.raises(ValidationError, match=match):
        validate_shares(shares)


PASSPORT = {
    "actor": "mgr",
    "number": "GB-12345",
    "issuer": "Weatherbys",
    "issued_on": "2021-01-10",
    "expires_on": "2031-01-09",
    "microchip": "981020031234567",
}


def test_passport_set_show_replace_and_warning(yard_store: Store) -> None:
    horse = make(yard_store)
    ref = str(horse["ref"])
    with pytest.raises(NotFoundError, match="no passport"):
        get_passport(yard_store, ref)
    saved = set_passport(yard_store, ref, **PASSPORT)  # type: ignore[arg-type]
    assert saved["microchip"] == "981020031234567"
    assert get_passport(yard_store, ref)["number"] == "GB-12345"
    soon = set_passport(yard_store, ref, **{**PASSPORT, "expires_on": "2027-01-15"})  # type: ignore[arg-type]
    assert soon["expires_on"] == "2027-01-15"
    shown = show_horse(yard_store, ref, today=TODAY)
    assert shown["passport_warning"] == "expires_soon"


def test_passport_conflicts_and_validation(yard_store: Store) -> None:
    first = make(yard_store, name="Amber")
    second = make(yard_store, name="Basil")
    set_passport(yard_store, str(first["ref"]), **PASSPORT)  # type: ignore[arg-type]
    with pytest.raises(ConflictError, match="already registered"):
        set_passport(yard_store, str(second["ref"]), **PASSPORT)  # type: ignore[arg-type]
    with pytest.raises(ConflictError, match="already registered"):
        set_passport(yard_store, str(second["ref"]), **{**PASSPORT, "microchip": "981020031234568"})  # type: ignore[arg-type]
    other_issuer = set_passport(
        yard_store,
        str(second["ref"]),
        **{**PASSPORT, "issuer": "FEI", "microchip": "981020031234568"},
    )  # type: ignore[arg-type]
    assert other_issuer["issuer"] == "FEI"
    for bad in (
        {"microchip": "123"},
        {"microchip": "98102003123456A"},
        {"expires_on": "2020-01-01"},
        {"number": " "},
    ):
        with pytest.raises(ValidationError):
            set_passport(yard_store, str(first["ref"]), **{**PASSPORT, **bad})  # type: ignore[arg-type]
