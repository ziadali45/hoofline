"""Shared insurance test fixtures: policy, coverage, claim."""

from __future__ import annotations

from conftest import make_horse, make_owner
from hoofline import insurance
from hoofline.store import Store


def _call(
    fn: object, store: Store, args: dict[str, object], over: dict[str, object]
) -> dict[str, object]:
    args.update(over)
    return fn(store, **args)  # type: ignore[operator,arg-type]


def make_policy(store: Store, **over: object) -> dict[str, object]:
    horse = over.pop("horse_ref", None) or str(make_horse(store)["ref"])
    owner = over.pop("owner_ref", None) or str(make_owner(store)["ref"])
    args: dict[str, object] = {
        "actor": "jo",
        "horse_ref": horse,
        "owner_ref": owner,
        "insurer": "EquiCover",
        "policy_number": "EQ-100",
        "starts_on": "2026-01-01",
        "ends_on": "2026-12-31",
        "premium_cents": 120_000,
        "sum_insured_cents": 5_000_000,
        "excess_cents": 25_000,
    }
    return _call(insurance.add_policy, store, args, over)


def make_coverage(store: Store, policy_ref: str, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "policy_ref": policy_ref,
        "kind": "vet_fees",
        "limit_cents": 1_000_000,
        "excess_cents": 25_000,
        "waiting_days": 14,
    }
    return _call(insurance.add_coverage, store, args, over)


def insurance_setup(store: Store) -> dict[str, str]:
    policy = make_policy(store)
    coverage = make_coverage(store, str(policy["ref"]))
    insurance.activate_policy(store, actor="jo", ref=str(policy["ref"]))
    return {
        "policy": str(policy["ref"]),
        "coverage": str(coverage["ref"]),
        "horse": str(policy["horse_ref"]),
        "owner": str(policy["owner_ref"]),
    }


def make_claim(store: Store, coverage_ref: str, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "coverage_ref": coverage_ref,
        "incident_on": "2026-03-01",
        "reported_on": "2026-03-03",
        "description": "colic surgery",
        "claimed_cents": 200_000,
    }
    return _call(insurance.file_claim, store, args, over)


def approved_claim(store: Store, coverage_ref: str, **over: object) -> dict[str, object]:
    claim = make_claim(store, coverage_ref, **over)
    ref = str(claim["ref"])
    insurance.review_claim(store, actor="jo", ref=ref)
    return insurance.decide_claim(
        store, actor="jo", ref=ref, approved_cents=175_000, decided_on="2026-03-10"
    )
