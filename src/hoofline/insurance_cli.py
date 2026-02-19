"""CLI parsers for ``insurance``; handlers in insurance_handlers."""

from __future__ import annotations

import argparse

from hoofline import insurance
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import page_args as _page_args
from hoofline.cli_common import ref_command as _ref


def _sub(commands: argparse._SubParsersAction, name: str,  # type: ignore[type-arg]
         help_text: str) -> argparse._SubParsersAction:  # type: ignore[type-arg]
    parser = commands.add_parser(name, help=help_text)
    sub: argparse._SubParsersAction = parser.add_subparsers(  # type: ignore[type-arg]
        dest=f"{name}_command", required=True)
    return sub


def _listing(sub: argparse._SubParsersAction, help_text: str,  # type: ignore[type-arg]
             sort: str) -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = sub.add_parser("list", help=help_text)
    _page_args(parser, sort)
    return parser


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
