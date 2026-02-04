"""Dispatch for ``insurance`` CLI commands."""

from __future__ import annotations

import argparse
from collections.abc import Callable

from hoofline import insurance
from hoofline.cli_common import Result, migrated_store
from hoofline.cli_common import page_of as _page
from hoofline.cli_common import result as _result
from hoofline.errors import ValidationError
from hoofline.records import utc_today
from hoofline.store import Store

Moves = dict[str, Callable[[], dict[str, object]]]


def _dispatch(command: str, moves: Moves, entity: str) -> Result:
    """Run one mapped mutation command or raise a typed error."""
    action = moves.get(command)
    if action is None:
        raise ValidationError(f"unknown {entity} command: {command}")
    return _result(action())


def _handle_policy(store: Store, args: argparse.Namespace) -> Result:
    command = args.policy_command
    if command == "add":
        return _result(insurance.add_policy(
            store, actor=args.actor, horse_ref=args.horse, owner_ref=args.owner,
            insurer=args.insurer, policy_number=args.policy_number,
            starts_on=args.starts_on, ends_on=args.ends_on,
            premium_cents=args.premium_cents, sum_insured_cents=args.sum_insured_cents,
            excess_cents=args.excess_cents))
    if command == "show":
        return _result(insurance.get_policy(store, args.ref))
    if command == "list":
        return _result(insurance.list_policies(
            store, page=_page(args), sort=args.sort, status=args.status,
            horse_ref=args.horse, owner_ref=args.owner, insurer=args.insurer,
            expiring_before=args.expiring_before))
    moves = {"activate": lambda: insurance.activate_policy(
                 store, actor=args.actor, ref=args.ref, on=args.on),
             "lapse": lambda: insurance.lapse_policy(
                 store, actor=args.actor, ref=args.ref, note=args.note),
             "reinstate": lambda: insurance.reinstate_policy(
                 store, actor=args.actor, ref=args.ref, on=args.on),
             "expire": lambda: insurance.expire_policy(
                 store, actor=args.actor, ref=args.ref, on=args.on),
             "cancel": lambda: insurance.cancel_policy(
                 store, actor=args.actor, ref=args.ref, reason=args.reason)}
    return _dispatch(command, moves, "policy")


def _handle_coverage(store: Store, args: argparse.Namespace) -> Result:
    command = args.coverage_command
    if command == "add":
        return _result(insurance.add_coverage(
            store, actor=args.actor, policy_ref=args.policy, kind=args.kind,
            limit_cents=args.limit_cents, excess_cents=args.excess_cents,
            waiting_days=args.waiting_days, note=args.note))
    if command == "show":
        return _result(insurance.get_coverage(store, args.ref))
    if command == "list":
        return _result(insurance.list_coverage(
            store, page=_page(args), sort=args.sort, status=args.status, kind=args.kind,
            policy_ref=args.policy, horse_ref=args.horse))
    if command == "status":
        return _result(insurance.set_coverage_status(
            store, actor=args.actor, ref=args.ref, status=args.status))
    if command == "terms":
        return _result(insurance.set_coverage_terms(
            store, actor=args.actor, ref=args.ref, limit_cents=args.limit_cents,
            excess_cents=args.excess_cents, waiting_days=args.waiting_days))
    raise ValidationError(f"unknown coverage command: {command}")


def _handle_claim(store: Store, args: argparse.Namespace) -> Result:
    command = args.claim_command
    if command == "file":
        return _result(insurance.file_claim(
            store, actor=args.actor, coverage_ref=args.coverage,
            incident_on=args.incident_on, reported_on=args.reported_on,
            description=args.description, claimed_cents=args.claimed_cents))
    if command == "show":
        return _result(insurance.get_claim(store, args.ref))
    if command == "list":
        return _result(insurance.list_claims(
            store, page=_page(args), sort=args.sort, status=args.status, kind=args.kind,
            policy_ref=args.policy, coverage_ref=args.coverage, horse_ref=args.horse))
    moves = {"review": lambda: insurance.review_claim(
                 store, actor=args.actor, ref=args.ref),
             "decide": lambda: insurance.decide_claim(
                 store, actor=args.actor, ref=args.ref,
                 approved_cents=args.approved_cents, decided_on=args.decided_on,
                 note=args.note),
             "deny": lambda: insurance.deny_claim(
                 store, actor=args.actor, ref=args.ref, note=args.note,
                 decided_on=args.decided_on),
             "withdraw": lambda: insurance.withdraw_claim(
                 store, actor=args.actor, ref=args.ref, reason=args.reason,
                 decided_on=args.decided_on)}
    return _dispatch(command, moves, "claim")

