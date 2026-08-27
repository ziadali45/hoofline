"""Dispatch for ``insurance`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import insurance
from hoofline.cli_common import Result, migrated_store, unknown_command
from hoofline.cli_common import dispatch_moves as _dispatch
from hoofline.cli_common import page_of as _page
from hoofline.cli_common import result as _result
from hoofline.cli_common import today_from_args as _today
from hoofline.store import Store


def _handle_policy(store: Store, args: argparse.Namespace) -> Result:
    command = args.policy_command
    if command == "add":
        return _result(
            insurance.add_policy(
                store,
                actor=args.actor,
                horse_ref=args.horse,
                owner_ref=args.owner,
                insurer=args.insurer,
                policy_number=args.policy_number,
                starts_on=args.starts_on,
                ends_on=args.ends_on,
                premium_cents=args.premium_cents,
                sum_insured_cents=args.sum_insured_cents,
                excess_cents=args.excess_cents,
            )
        )
    if command == "show":
        return _result(insurance.get_policy(store, args.ref))
    if command == "list":
        return _result(
            insurance.list_policies(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                horse_ref=args.horse,
                owner_ref=args.owner,
                insurer=args.insurer,
                expiring_before=args.expiring_before,
            )
        )
    moves = {
        "activate": lambda: insurance.activate_policy(
            store, actor=args.actor, ref=args.ref, on=args.on
        ),
        "lapse": lambda: insurance.lapse_policy(
            store, actor=args.actor, ref=args.ref, note=args.note
        ),
        "reinstate": lambda: insurance.reinstate_policy(
            store, actor=args.actor, ref=args.ref, on=args.on
        ),
        "expire": lambda: insurance.expire_policy(
            store, actor=args.actor, ref=args.ref, on=args.on
        ),
        "cancel": lambda: insurance.cancel_policy(
            store, actor=args.actor, ref=args.ref, reason=args.reason
        ),
    }
    return _dispatch(command, moves, "policy")


def _handle_coverage(store: Store, args: argparse.Namespace) -> Result:
    command = args.coverage_command
    if command == "add":
        return _result(
            insurance.add_coverage(
                store,
                actor=args.actor,
                policy_ref=args.policy,
                kind=args.kind,
                limit_cents=args.limit_cents,
                excess_cents=args.excess_cents,
                waiting_days=args.waiting_days,
                note=args.note,
            )
        )
    if command == "show":
        return _result(insurance.get_coverage(store, args.ref))
    if command == "list":
        return _result(
            insurance.list_coverage(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                kind=args.kind,
                policy_ref=args.policy,
                horse_ref=args.horse,
            )
        )
    if command == "status":
        return _result(
            insurance.set_coverage_status(store, actor=args.actor, ref=args.ref, status=args.status)
        )
    if command == "terms":
        return _result(
            insurance.set_coverage_terms(
                store,
                actor=args.actor,
                ref=args.ref,
                limit_cents=args.limit_cents,
                excess_cents=args.excess_cents,
                waiting_days=args.waiting_days,
            )
        )
    raise unknown_command("coverage", command)


def _handle_claim(store: Store, args: argparse.Namespace) -> Result:
    command = args.claim_command
    if command == "file":
        return _result(
            insurance.file_claim(
                store,
                actor=args.actor,
                coverage_ref=args.coverage,
                incident_on=args.incident_on,
                reported_on=args.reported_on,
                description=args.description,
                claimed_cents=args.claimed_cents,
            )
        )
    if command == "show":
        return _result(insurance.get_claim(store, args.ref))
    if command == "list":
        return _result(
            insurance.list_claims(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                kind=args.kind,
                policy_ref=args.policy,
                coverage_ref=args.coverage,
                horse_ref=args.horse,
            )
        )
    moves = {
        "review": lambda: insurance.review_claim(store, actor=args.actor, ref=args.ref),
        "decide": lambda: insurance.decide_claim(
            store,
            actor=args.actor,
            ref=args.ref,
            approved_cents=args.approved_cents,
            decided_on=args.decided_on,
            note=args.note,
        ),
        "deny": lambda: insurance.deny_claim(
            store, actor=args.actor, ref=args.ref, note=args.note, decided_on=args.decided_on
        ),
        "withdraw": lambda: insurance.withdraw_claim(
            store, actor=args.actor, ref=args.ref, reason=args.reason, decided_on=args.decided_on
        ),
    }
    return _dispatch(command, moves, "claim")


def _handle_payout(store: Store, args: argparse.Namespace) -> Result:
    command = args.payout_command
    if command == "record":
        return _result(
            insurance.record_payout(
                store,
                actor=args.actor,
                claim_ref=args.claim,
                amount_cents=args.amount_cents,
                paid_on=args.paid_on,
                method=args.method,
                payee=args.payee,
                external_ref=args.external_ref,
            )
        )
    if command == "show":
        return _result(insurance.get_payout(store, args.ref))
    if command == "list":
        return _result(
            insurance.list_payouts(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                method=args.method,
                claim_ref=args.claim,
                policy_ref=args.policy,
                from_on=args.from_on,
                to_on=args.to_on,
            )
        )
    if command == "void":
        return _result(
            insurance.void_payout(store, actor=args.actor, ref=args.ref, reason=args.reason)
        )
    raise unknown_command("payout", command)


def _handle_renewal(store: Store, args: argparse.Namespace) -> Result:
    command = args.renewal_command
    if command == "schedule":
        return _result(
            insurance.schedule_renewal(
                store, actor=args.actor, policy_ref=args.policy, due_on=args.due_on
            )
        )
    if command == "show":
        return _result(insurance.get_renewal(store, args.ref))
    if command == "list":
        return _result(
            insurance.list_renewals(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                policy_ref=args.policy,
                horse_ref=args.horse,
                due_before=args.due_before,
            )
        )
    moves = {
        "offer": lambda: insurance.offer_renewal(
            store,
            actor=args.actor,
            ref=args.ref,
            premium_cents=args.premium_cents,
            offered_on=args.offered_on,
            note=args.note,
        ),
        "accept": lambda: insurance.accept_renewal(
            store,
            actor=args.actor,
            ref=args.ref,
            policy_number=args.policy_number,
            decided_on=args.decided_on,
            starts_on=args.starts_on,
            ends_on=args.ends_on,
        ),
        "decline": lambda: insurance.decline_renewal(
            store, actor=args.actor, ref=args.ref, decided_on=args.decided_on, note=args.note
        ),
        "expire": lambda: insurance.expire_renewal(
            store, actor=args.actor, ref=args.ref, on=args.on
        ),
    }
    return _dispatch(command, moves, "renewal")


_HANDLERS = {"policy": _handle_policy, "coverage": _handle_coverage,
             "claim": _handle_claim, "payout": _handle_payout,
             "renewal": _handle_renewal}


def handle_insurance_command(args: argparse.Namespace) -> Result:
    """Dispatch an ``insurance`` invocation; migrations apply first."""
    with migrated_store(args) as store:
        command = args.insurance_command
        handler = _HANDLERS.get(command)
        if handler is not None:
            return handler(store, args)
        if command == "attention":
            return _result(insurance.attention_report(store, today=_today(args)))
        if command == "metrics":
            return _result(insurance.insurance_metrics(store))
        if command == "health":
            return _result(insurance.insurance_health(store, today=_today(args)))
        raise unknown_command("insurance", command)

