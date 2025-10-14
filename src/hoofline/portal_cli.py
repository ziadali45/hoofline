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
        dest="token_command", required=True)
    issue = sub.add_parser("issue", help="issue a scoped, expiring token (shown once)")
    _actor(issue)
    issue.add_argument("--owner", required=True, help="owner ref")
    issue.add_argument("--label", required=True)
    issue.add_argument("--scope", action="append", required=True, choices=portal.SCOPES,
                       dest="scopes", help="repeat per scope")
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
