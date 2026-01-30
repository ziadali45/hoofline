"""CLI parsers for ``insurance``; handlers in insurance_handlers."""

from __future__ import annotations

import argparse

from hoofline import insurance
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import listing_command as _listing
from hoofline.cli_common import ref_command as _ref
from hoofline.cli_common import sub_commands as _sub


def _policy_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "policy", "insurance policies")
    add = sub.add_parser("add", help="add a draft policy")
    _actor(add)
    add.add_argument("--horse", required=True)
    add.add_argument("--owner", required=True)
    add.add_argument("--insurer", required=True)
    add.add_argument("--policy-number", required=True)
    add.add_argument("--starts-on", required=True, help="YYYY-MM-DD")
    add.add_argument("--ends-on", required=True, help="YYYY-MM-DD")
    add.add_argument("--premium-cents", type=int, required=True)
    add.add_argument("--sum-insured-cents", type=int, required=True)
    add.add_argument("--excess-cents", type=int, required=True)
    _ref(sub, "show", "show one policy")
    listing = _listing(sub, "list policies", "ends_on")
    listing.add_argument("--status", choices=insurance.POLICY_STATUSES)
    for flag in ("--horse", "--owner", "--insurer", "--expiring-before"):
        listing.add_argument(flag)
    activate = _ref(sub, "activate", "activate a draft policy", actor=True)
    activate.add_argument("--on", help="YYYY-MM-DD, defaults to starts_on")
    lapse = _ref(sub, "lapse", "lapse an active policy", actor=True)
    lapse.add_argument("--note", required=True)
    reinstate = _ref(sub, "reinstate", "reinstate a lapsed policy", actor=True)
    reinstate.add_argument("--on", required=True, help="YYYY-MM-DD")
    expire = _ref(sub, "expire", "expire a policy past its term", actor=True)
    expire.add_argument("--on", required=True, help="YYYY-MM-DD")
    cancel = _ref(sub, "cancel", "cancel a policy", actor=True)
    cancel.add_argument("--reason", required=True)


def _coverage_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "coverage", "policy coverage lines")
    add = sub.add_parser("add", help="add a coverage line")
    _actor(add)
    add.add_argument("--policy", required=True)
    add.add_argument("--kind", required=True, choices=insurance.COVERAGE_KINDS)
    add.add_argument("--limit-cents", type=int, required=True)
    add.add_argument("--excess-cents", type=int, required=True)
    add.add_argument("--waiting-days", type=int, default=0)
    add.add_argument("--note")
    _ref(sub, "show", "show one coverage line")
    listing = _listing(sub, "list coverage lines", "kind")
    listing.add_argument("--status", choices=insurance.COVERAGE_STATUSES)
    listing.add_argument("--kind", choices=insurance.COVERAGE_KINDS)
    listing.add_argument("--policy")
    listing.add_argument("--horse")
    status = _ref(sub, "status", "exclude or reinstate coverage", actor=True)
    status.add_argument("--status", required=True, choices=insurance.COVERAGE_STATUSES)
    terms = _ref(sub, "terms", "endorse coverage terms", actor=True)
    terms.add_argument("--limit-cents", type=int, required=True)
    terms.add_argument("--excess-cents", type=int, required=True)
    terms.add_argument("--waiting-days", type=int, required=True)


def _claim_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "claim", "insurance claims")
    add = sub.add_parser("file", help="file a claim")
    _actor(add)
    add.add_argument("--coverage", required=True)
    add.add_argument("--incident-on", required=True, help="YYYY-MM-DD")
    add.add_argument("--reported-on", required=True, help="YYYY-MM-DD")
    add.add_argument("--description", required=True)
    add.add_argument("--claimed-cents", type=int, required=True)
    _ref(sub, "show", "show one claim")
    listing = _listing(sub, "list claims", "reported_on")
    listing.add_argument("--status", choices=insurance.CLAIM_STATUSES)
    listing.add_argument("--kind", choices=insurance.COVERAGE_KINDS)
    for flag in ("--policy", "--coverage", "--horse"):
        listing.add_argument(flag)
    _ref(sub, "review", "move a claim to under review", actor=True)
    decide = _ref(sub, "decide", "approve a claim in full or part", actor=True)
    decide.add_argument("--approved-cents", type=int, required=True)
    decide.add_argument("--decided-on", required=True, help="YYYY-MM-DD")
    decide.add_argument("--note")
    deny = _ref(sub, "deny", "deny a claim under review", actor=True)
    deny.add_argument("--note", required=True)
    deny.add_argument("--decided-on", required=True, help="YYYY-MM-DD")
    withdraw = _ref(sub, "withdraw", "withdraw a claim", actor=True)
    withdraw.add_argument("--reason", required=True)
    withdraw.add_argument("--decided-on", required=True, help="YYYY-MM-DD")


def _payout_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "payout", "claim payouts")
    add = sub.add_parser("record", help="record a payout")
    _actor(add)
    add.add_argument("--claim", required=True)
    add.add_argument("--amount-cents", type=int, required=True)
    add.add_argument("--paid-on", required=True, help="YYYY-MM-DD")
    add.add_argument("--method", required=True, choices=insurance.PAYOUT_METHODS)
    add.add_argument("--payee", required=True)
    add.add_argument("--external-ref")
    _ref(sub, "show", "show one payout")
    listing = _listing(sub, "list payouts", "paid_on")
    listing.add_argument("--status", choices=insurance.PAYOUT_STATUSES)
    listing.add_argument("--method", choices=insurance.PAYOUT_METHODS)
    for flag in ("--claim", "--policy", "--from", "--to"):
        listing.add_argument(flag, dest=flag[2:].replace("-", "_") + ("_on" if flag in
                             ("--from", "--to") else ""))
    void = _ref(sub, "void", "void a recorded payout", actor=True)
    void.add_argument("--reason", required=True)


def _renewal_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "renewal", "policy renewals")
    schedule = sub.add_parser("schedule", help="schedule a renewal")
    _actor(schedule)
    schedule.add_argument("--policy", required=True)
    schedule.add_argument("--due-on", help="YYYY-MM-DD, defaults to policy end")
    _ref(sub, "show", "show one renewal")
    listing = _listing(sub, "list renewals", "due_on")
    listing.add_argument("--status", choices=insurance.RENEWAL_STATUSES)
    for flag in ("--policy", "--horse", "--due-before"):
        listing.add_argument(flag)
    offer = _ref(sub, "offer", "offer renewal terms", actor=True)
    offer.add_argument("--premium-cents", type=int, required=True)
    offer.add_argument("--offered-on", required=True, help="YYYY-MM-DD")
    offer.add_argument("--note")
    accept = _ref(sub, "accept", "accept a renewal offer", actor=True)
    accept.add_argument("--policy-number", required=True)
    accept.add_argument("--decided-on", required=True, help="YYYY-MM-DD")
    accept.add_argument("--starts-on", help="YYYY-MM-DD")
    accept.add_argument("--ends-on", help="YYYY-MM-DD")
    decline = _ref(sub, "decline", "decline a renewal", actor=True)
    decline.add_argument("--decided-on", required=True, help="YYYY-MM-DD")
    decline.add_argument("--note")
    expire = _ref(sub, "expire", "expire a past-due renewal", actor=True)
    expire.add_argument("--on", required=True, help="YYYY-MM-DD")


def add_insurance_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register ``insurance`` with its entity groups and reports."""
    parser = sub.add_parser("insurance", help="horse insurance and claims")
    commands = parser.add_subparsers(dest="insurance_command", required=True)
    _policy_parser(commands)
    _coverage_parser(commands)
    _claim_parser(commands)
    _payout_parser(commands)
    _renewal_parser(commands)
    attention = commands.add_parser("attention", help="expiring, lapsed, aged, due")
    attention.add_argument("--today", help="YYYY-MM-DD")
    commands.add_parser("metrics", help="insurance counters")
    health = commands.add_parser("health", help="insurance health")
    health.add_argument("--today", help="YYYY-MM-DD")
