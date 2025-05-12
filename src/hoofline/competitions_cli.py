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


def _add_class_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("class", help="competition classes")
    commands = parser.add_subparsers(dest="class_command", required=True)
    add = commands.add_parser("add", help="add a class to a competition")
    _actor(add)
    add.add_argument("competition", help="competition ref, e.g. CMP-ABC123")
    add.add_argument("--code", required=True)
    add.add_argument("--name", required=True)
    add.add_argument("--entry-fee-cents", type=int, required=True)
    add.add_argument("--max-entries", type=int, required=True)
    listing = commands.add_parser("list", help="list classes of a competition")
    listing.add_argument("competition")
    _page_args(listing, "code")
    show = commands.add_parser("show", help="show one class")
    show.add_argument("competition")
    show.add_argument("code")
    fee = commands.add_parser("set-fee", help="reprice a class (snapshots unchanged)")
    _actor(fee)
    fee.add_argument("competition")
    fee.add_argument("code")
    fee.add_argument("--entry-fee-cents", type=int, required=True)
    cap = commands.add_parser("set-capacity", help="resize a class capacity")
    _actor(cap)
    cap.add_argument("competition")
    cap.add_argument("code")
    cap.add_argument("--max-entries", type=int, required=True)


def _add_entry_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("entry", help="competition entries")
    commands = parser.add_subparsers(dest="entry_command", required=True)
    add = commands.add_parser("add", help="enter a horse and rider")
    _actor(add)
    add.add_argument("competition")
    add.add_argument("--class", dest="class_code", required=True)
    add.add_argument("--horse", required=True, help="horse ref")
    add.add_argument("--rider-name", required=True)
    add.add_argument("--owner", required=True, help="owner ref")
    add.add_argument("--today", help="YYYY-MM-DD (default: UTC today)")
    listing = commands.add_parser("list", help="list entries")
    listing.add_argument("--competition")
    listing.add_argument("--class", dest="class_code")
    listing.add_argument("--status", choices=competition.ENTRY_STATUSES)
    _page_args(listing, "entered_on")
    show = commands.add_parser("show", help="show one entry")
    show.add_argument("ref")
    withdraw = commands.add_parser("withdraw", help="withdraw with tiered refund")
    _actor(withdraw)
    withdraw.add_argument("ref")
    withdraw.add_argument("--today", help="YYYY-MM-DD (default: UTC today)")
    withdraw.add_argument("--reason")
    start = commands.add_parser("start", help="mark an entry started")
    _actor(start)
    start.add_argument("ref")
    fee = commands.add_parser("fee", help="show an entry fee row")
    fee.add_argument("ref")
    link = commands.add_parser("link-invoice", help="bill a fee on an invoice")
    _actor(link)
    link.add_argument("ref")
    link.add_argument("--invoice", required=True, help="invoice ref")


def _add_result_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("result", help="competition results")
    commands = parser.add_subparsers(dest="result_command", required=True)
    record = commands.add_parser("record", help="record a started entry's result")
    _actor(record)
    record.add_argument("entry")
    record.add_argument("--outcome", required=True, choices=competition.RESULT_OUTCOMES)
    record.add_argument("--placing", type=int)
    record.add_argument("--score-x100", type=int)
    record.add_argument("--prize-cents", type=int, default=0)
    record.add_argument("--tied", action="store_true")
    record.add_argument("--notes")
    listing = commands.add_parser("list", help="list results")
    listing.add_argument("--competition")
    listing.add_argument("--class", dest="class_code")
    _page_args(listing, "placing")


def add_competition_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register competition/class/entry/result on the foundation parser."""
    _add_competition_parser(sub)
    _add_class_parser(sub)
    _add_entry_parser(sub)
    _add_result_parser(sub)
