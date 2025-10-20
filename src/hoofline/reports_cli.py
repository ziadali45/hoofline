"""CLI parsers for ``report``; handlers in :mod:`hoofline.reports_handlers`."""

from __future__ import annotations

import argparse

from hoofline import reports
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import page_args as _page_args
from hoofline.cli_common import period_args as _period

ANALYTICS = ("occupancy", "revenue", "ageing", "lessons", "feed-cost",
             "health", "staff", "summary")


def _period_args(parser: argparse.ArgumentParser) -> None:
    _period(parser)
    parser.add_argument("--as-of", help="YYYY-MM-DD (default: period end minus a day)")


def _definition_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = commands.add_parser("definition", help="saved report definitions").add_subparsers(
        dest="definition_command", required=True)
    set_def = sub.add_parser("set", help="create or replace a definition")
    _actor(set_def)
    set_def.add_argument("--code", required=True)
    set_def.add_argument("--name", required=True)
    set_def.add_argument("--kind", required=True, choices=reports.KINDS)
    set_def.add_argument("--description")
    set_def.add_argument("--group-by", choices=reports.GROUPINGS)
    set_def.add_argument("--limit-rows", type=int)
    listing = sub.add_parser("list", help="list definitions")
    listing.add_argument("--kind", choices=reports.KINDS)
    listing.add_argument("--status", choices=reports.STATUSES)
    _page_args(listing, "code")
    sub.add_parser("show", help="show one definition").add_argument("code")
    for name in ("archive", "reactivate"):
        change = sub.add_parser(name, help=f"{name} a definition")
        _actor(change)
        change.add_argument("code")


def _analytics_parsers(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    for name in ANALYTICS:
        parser = commands.add_parser(name, help=f"{name} analytics for a period")
        _period_args(parser)
        parser.add_argument("--group-by", choices=reports.GROUPINGS)
