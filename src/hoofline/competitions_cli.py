"""CLI parsers for competition, class, entry, and result commands.

Global flags precede the subcommand: ``hoofline --db yard.db
--json competition list``. Text output mirrors JSON fields
exactly; money stays in USD cents in both. Mutations require
``--actor``; ``--today`` defaults to the current UTC date in the
handler and is echoed where it decides an outcome.
"""

from __future__ import annotations

import argparse

from hoofline import competition
from hoofline.lessons_cli import _actor, _page_args


def _competition_dates(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--name", required=True)
    parser.add_argument("--venue", required=True)
    parser.add_argument("--starts-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--ends-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--entries-close-on", required=True, help="YYYY-MM-DD")
    parser.add_argument("--notes")


def _add_competition_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("competition", help="competitions and classes")
    commands = parser.add_subparsers(dest="competition_command", required=True)
    create = commands.add_parser("create", help="create a draft competition")
    _actor(create)
    _competition_dates(create)
    update = commands.add_parser("update", help="replace draft competition fields")
    _actor(update)
    update.add_argument("ref")
    _competition_dates(update)
    listing = commands.add_parser("list", help="list competitions")
    listing.add_argument("--status", choices=competition.COMPETITION_STATUSES)
    listing.add_argument("--venue")
    _page_args(listing, "starts_on")
    show = commands.add_parser("show", help="show one competition")
    show.add_argument("ref")
    for name in ("open", "close", "start", "finish"):
        action = commands.add_parser(name, help=f"move competition to {name}")
        _actor(action)
        action.add_argument("ref")
        action.add_argument("--today", help="YYYY-MM-DD (default: UTC today)")
    cancel = commands.add_parser("cancel", help="cancel and refund live entries")
    _actor(cancel)
    cancel.add_argument("ref")
    cancel.add_argument("--today", help="YYYY-MM-DD (default: UTC today)")
    cancel.add_argument("--reason")
    fees = commands.add_parser("fees", help="fee totals per class")
    fees.add_argument("ref")
    commands.add_parser("metrics", help="aggregate competition metrics")
