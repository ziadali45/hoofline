"""CLI parsers for ``portal`` (owner tokens and self-service).
Global flags precede the subcommand: ``hoofline --db yard.db --json
portal token issue --actor jo --owner OWN-XXXXXX --label phone
--scope horses --scope invoices``. The raw token prints once at
issue/rotation. Text mirrors JSON; staff mutations require
``--actor``, owner actions authenticate with ``--token``.
Handlers: :mod:`hoofline.portal_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import portal
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import page_args as _page_args


def _token_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--token", required=True, help="raw portal token (hpt_...)")
    parser.add_argument("--at", help="ISO datetime with timezone")


def _token_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = commands.add_parser("token", help="portal access tokens").add_subparsers(
        dest="token_command", required=True
    )
    issue = sub.add_parser("issue", help="issue a scoped, expiring token (shown once)")
    _actor(issue)
    issue.add_argument("--owner", required=True, help="owner ref")
    issue.add_argument("--label", required=True)
    issue.add_argument(
        "--scope",
        action="append",
        required=True,
        choices=portal.SCOPES,
        dest="scopes",
        help="repeat per scope",
    )
    issue.add_argument("--ttl-days", type=int, default=30, help="1..365")
    issue.add_argument("--at", help="ISO datetime with timezone")
    listing = sub.add_parser("list", help="list tokens (never hashes)")
    listing.add_argument("--owner", help="owner ref filter")
    listing.add_argument("--status", choices=portal.TOKEN_STATUSES)
    listing.add_argument("--scope", choices=portal.SCOPES)
    _page_args(listing, "expires_at")
    sub.add_parser("show", help="show one token").add_argument("ref")
    revoke = sub.add_parser("revoke", help="revoke a token immediately")
    _actor(revoke)
    revoke.add_argument("ref")
    revoke.add_argument("--reason", required=True)
    revoke.add_argument("--at", help="ISO datetime with timezone")
    rotate = sub.add_parser("rotate", help="revoke and reissue, same label/scopes")
    _actor(rotate)
    rotate.add_argument("ref")
    rotate.add_argument("--ttl-days", type=int, default=30, help="1..365")
    rotate.add_argument("--at", help="ISO datetime with timezone")
    expire = sub.add_parser("expire", help="sweep past-expiry tokens to expired")
    _actor(expire)
    expire.add_argument("--at", help="ISO datetime with timezone")
    auth = sub.add_parser("auth", help="check a raw token (logs the attempt)")
    _token_arg(auth)
    auth.add_argument("--scope", choices=portal.SCOPES)


def _request_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = commands.add_parser("request", help="owner requests").add_subparsers(
        dest="request_command", required=True
    )
    create = sub.add_parser("create", help="submit a request as the token owner")
    _token_arg(create)
    create.add_argument("--kind", required=True, choices=portal.REQUEST_KINDS)
    create.add_argument("--subject", required=True)
    create.add_argument("--body", required=True)
    create.add_argument("--horse", help="horse ref (must be the owner's)")
    create.add_argument("--amount-cents", type=int, help="integer USD cents")
    listing = sub.add_parser("list", help="staff queue: all requests")
    listing.add_argument("--status", choices=portal.REQUEST_STATUSES)
    listing.add_argument("--kind", choices=portal.REQUEST_KINDS)
    listing.add_argument("--owner", help="owner ref filter")
    _page_args(listing, "created_at")
    mine = sub.add_parser("mine", help="the token owner's requests")
    _token_arg(mine)
    mine.add_argument("--status", choices=portal.REQUEST_STATUSES)
    _page_args(mine, "created_at")
    sub.add_parser("show", help="show one request").add_argument("ref")
    decide = sub.add_parser("decide", help="approve or reject a pending request")
    _actor(decide)
    decide.add_argument("ref")
    decide.add_argument("--decision", required=True, choices=("approved", "rejected"))
    decide.add_argument("--note", required=True)
    decide.add_argument("--at", help="ISO datetime with timezone")
    for name, help_text in (
        ("cancel", "staff-cancel a pending request"),
        ("comment", "staff comment on a request"),
    ):
        parser = sub.add_parser(name, help=help_text)
        _actor(parser)
        parser.add_argument("ref")
        parser.add_argument("--reason" if name == "cancel" else "--note", required=True)
        parser.add_argument("--at", help="ISO datetime with timezone")
    for name, help_text in (
        ("cancel-own", "cancel your own pending request"),
        ("comment-own", "comment on your own request"),
    ):
        parser = sub.add_parser(name, help=help_text)
        _token_arg(parser)
        parser.add_argument("ref")
        parser.add_argument("--reason" if name == "cancel-own" else "--note", required=True)
    events = sub.add_parser("events", help="request event trail")
    events.add_argument("ref")
    _page_args(events, "at")


def add_portal_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register the ``portal`` parser."""
    commands = sub.add_parser("portal", help="owner portal tokens and self-service")
    commands = commands.add_subparsers(dest="portal_command", required=True)
    _token_parser(commands)
    _request_parser(commands)
    view = commands.add_parser("view", help="one scoped owner view")
    _token_arg(view)
    view.add_argument("--scope", required=True, choices=portal.SCOPES)
    access = commands.add_parser("access", help="access log").add_subparsers(
        dest="access_command", required=True
    )
    listing = access.add_parser("list", help="allowed and denied attempts")
    listing.add_argument("--result", choices=("allowed", "denied"))
    listing.add_argument("--owner", help="owner ref filter")
    listing.add_argument("--action", choices=portal.ACCESS_ACTIONS)
    _page_args(listing, "at")
    metrics = commands.add_parser("metrics", help="aggregate portal metrics")
    metrics.add_argument("--at", help="ISO datetime with timezone")
