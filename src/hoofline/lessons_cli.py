"""CLI parsers for ``instructor`` and ``lesson`` commands.

Global flags precede the subcommand: ``hoofline --db yard.db
--json lesson list``. Text output mirrors JSON fields exactly;
money stays in USD cents in both. Mutations require ``--actor``.
Handlers live in :mod:`hoofline.lessons_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import lesson


def _page_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def _add_instructor_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    instructor = sub.add_parser("instructor", help="lesson instructors")
    commands = instructor.add_subparsers(dest="instructor_command", required=True)
    add = commands.add_parser("add", help="add an instructor")
    _actor(add)
    add.add_argument("--name", required=True)
    add.add_argument("--qualifications")
    add.add_argument("--hourly-cents", type=int, required=True)
    listing = commands.add_parser("list", help="list instructors")
    listing.add_argument("--status", choices=lesson.INSTRUCTOR_STATUSES)
    _page_args(listing, "name")
    show = commands.add_parser("show", help="show one instructor")
    show.add_argument("ref")
    for name in ("activate", "deactivate"):
        change = commands.add_parser(name, help=f"{name} an instructor")
        _actor(change)
        change.add_argument("ref")
    pay = commands.add_parser("pay", help="pay accrual for completed lessons")
    pay.add_argument("ref")
    pay.add_argument("--from", dest="from_date", required=True, help="YYYY-MM-DD")
    pay.add_argument("--to", dest="to_date", required=True, help="YYYY-MM-DD")


def _add_type_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    type_parser = commands.add_parser("type", help="lesson types")
    type_commands = type_parser.add_subparsers(dest="type_command", required=True)
    set_type = type_commands.add_parser("set", help="create or update a lesson type")
    _actor(set_type)
    set_type.add_argument("--code", required=True)
    set_type.add_argument("--name", required=True)
    set_type.add_argument("--duration-min", type=int, required=True)
    set_type.add_argument("--price-cents", type=int, required=True)
    set_type.add_argument("--max-riders", type=int, required=True)
    set_type.add_argument("--tax-bp", type=int, required=True)
    listing = type_commands.add_parser("list", help="list lesson types")
    _page_args(listing, "code")
    show = type_commands.add_parser("show", help="show one lesson type")
    show.add_argument("code")


def _add_package_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    package = commands.add_parser("package", help="prepaid lesson packages")
    package_commands = package.add_subparsers(dest="package_command", required=True)
    sell = package_commands.add_parser("sell", help="sell a prepaid package")
    _actor(sell)
    sell.add_argument("--owner", required=True, help="owner ref, e.g. OWN-ABC123")
    sell.add_argument("--type", required=True, help="lesson type code")
    sell.add_argument("--credits", type=int, required=True)
    sell.add_argument("--expires-on", required=True, help="YYYY-MM-DD")
    sell.add_argument("--price-cents", type=int, required=True)
    balance = package_commands.add_parser("balance", help="package credit balance")
    balance.add_argument("ref")
    listing = package_commands.add_parser("list", help="list packages")
    listing.add_argument("--owner", help="owner ref filter")
    _page_args(listing, "expires_on")
