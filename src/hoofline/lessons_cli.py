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
