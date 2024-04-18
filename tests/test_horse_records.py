"""Ownership shares and passports: sums, primaries, uniqueness."""

import pytest
from test_horses import TODAY, make

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horse_records import get_passport, set_passport, set_shares, validate_shares
from hoofline.horses import owners_of, show_horse, transition_horse
from hoofline.store import Store


def test_set_shares_split_and_replace(yard_store: Store) -> None:
    horse = make(yard_store)
    ref = str(horse["ref"])
    owners = set_shares(yard_store, ref, actor="mgr",
                        shares=[(11, 6000, True), (12, 4000, False)])
    assert owners == [{"owner_id": 11, "share_bp": 6000, "is_primary": 1},
                      {"owner_id": 12, "share_bp": 4000, "is_primary": 0}]
    replaced = set_shares(yard_store, ref, actor="mgr", shares=[(13, 10000, True)])
    assert replaced == [{"owner_id": 13, "share_bp": 10000, "is_primary": 1}]
    assert show_horse(yard_store, ref, today=TODAY)["owners"] == replaced
    actions = [row["action"] for row in yard_store.query(
        "SELECT action FROM audit_log ORDER BY id")]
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
