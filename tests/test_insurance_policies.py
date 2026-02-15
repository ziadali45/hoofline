"""Insurance policies: creation, activation, lifecycle."""

from __future__ import annotations

import pytest
from tests.insurance_fixtures import insurance_setup, make_coverage, make_policy

from hoofline import insurance
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.store import Store


def test_add_policy_draft_defaults(yard_store: Store) -> None:
    policy = make_policy(yard_store)
    assert str(policy["ref"]).startswith("POL-")
    assert policy["status"] == "draft" and policy["insurer"] == "EquiCover"
    assert policy["premium_cents"] == 120_000
    assert policy["active_coverage_count"] == 0 and policy["open_claim_count"] == 0
    assert policy["horse_name"] == "Amber" and policy["owner_name"] == "Sam Reed"


@pytest.mark.parametrize(("over", "match"), [
    ({"ends_on": "2026-01-01"}, "ends_on must follow"),
    ({"premium_cents": 0}, "premium_cents must be positive"),
    ({"excess_cents": 5_000_000}, "excess_cents must stay below"),
    ({"starts_on": "01/01/2026"}, "starts_on must be an ISO date"),
    ({"actor": ""}, "actor must not be blank"),
])
def test_add_policy_validation(yard_store: Store, over: dict[str, object],
                               match: str) -> None:
    with pytest.raises(ValidationError, match=match):
        make_policy(yard_store, **over)
    with pytest.raises(NotFoundError, match="policy not found"):
        insurance.get_policy(yard_store, "POL-NOPE00")


def test_duplicate_policy_number_conflicts(yard_store: Store) -> None:
    policy = make_policy(yard_store)
    with pytest.raises(ConflictError, match="already uses this policy_number"):
        make_policy(yard_store, horse_ref=policy["horse_ref"],
                    owner_ref=policy["owner_ref"])


def test_activation_needs_coverage_and_unique_active(yard_store: Store) -> None:
    refs = insurance_setup(yard_store)
    second = make_policy(yard_store, horse_ref=refs["horse"], owner_ref=refs["owner"],
                         policy_number="EQ-200")
    with pytest.raises(ConflictError, match="needs active coverage"):
        insurance.activate_policy(yard_store, actor="jo", ref=str(second["ref"]))
    make_coverage(yard_store, str(second["ref"]))
    with pytest.raises(ConflictError, match="already has an active policy"):
        insurance.activate_policy(yard_store, actor="jo", ref=str(second["ref"]))
    with pytest.raises(ConflictError, match="outside policy term"):
        insurance.activate_policy(yard_store, actor="jo", ref=refs["policy"],
                                  on="2027-01-01")
