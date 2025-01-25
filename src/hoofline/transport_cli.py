"""CLI parsers for ``vehicle``, ``hire-box``, and ``transport``.

Global flags precede the subcommand: ``hoofline --db yard.db
--json transport manifest TRN-ABC123``. Text output mirrors JSON
fields exactly; money stays in USD cents and distance in km x10 in
both. Mutations require ``--actor``. Handlers live in
:mod:`hoofline.transport_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import transport


def _page_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def _add_vehicle_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    vehicle = sub.add_parser("vehicle", help="lorries and trailers")
    commands = vehicle.add_subparsers(dest="vehicle_command", required=True)
    add = commands.add_parser("add", help="add a vehicle")
    _actor(add)
    add.add_argument("--name", required=True)
    add.add_argument("--kind", required=True, choices=transport.VEHICLE_KINDS)
    add.add_argument("--capacity-horses", type=int, required=True)
    add.add_argument("--plate", required=True)
    add.add_argument("--base-cents", type=int, required=True)
    add.add_argument("--per-km-cents", type=int, required=True)
    listing = commands.add_parser("list", help="list vehicles")
    listing.add_argument("--status", choices=transport.VEHICLE_STATUSES)
    listing.add_argument("--kind", choices=transport.VEHICLE_KINDS)
    _page_args(listing, "name")
    show = commands.add_parser("show", help="show one vehicle")
    show.add_argument("ref")
    for name in ("activate", "maintenance", "retire"):
        change = commands.add_parser(name, help=f"move vehicle to {name}")
        _actor(change)
        change.add_argument("ref")
    rates = commands.add_parser("rates", help="update base/per-km rates")
    _actor(rates)
    rates.add_argument("ref")
    rates.add_argument("--base-cents", type=int, required=True)
    rates.add_argument("--per-km-cents", type=int, required=True)


def _add_hire_box_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    box = sub.add_parser("hire-box", help="travelling hire boxes")
    commands = box.add_subparsers(dest="hire_box_command", required=True)
    add = commands.add_parser("add", help="add a hire box")
    _actor(add)
    add.add_argument("--name", required=True)
    add.add_argument("--capacity-horses", type=int, required=True)
    add.add_argument("--daily-cents", type=int, required=True)
    listing = commands.add_parser("list", help="list hire boxes")
    listing.add_argument("--status", choices=transport.HIRE_BOX_STATUSES)
    _page_args(listing, "name")
    show = commands.add_parser("show", help="show one hire box")
    show.add_argument("ref")
    for name in ("available", "maintenance", "retire"):
        change = commands.add_parser(name, help=f"move hire box to {name}")
        _actor(change)
        change.add_argument("ref")
    rate = commands.add_parser("rate", help="update the daily rate")
    _actor(rate)
    rate.add_argument("ref")
    rate.add_argument("--daily-cents", type=int, required=True)


def _add_book_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    book = commands.add_parser("book", help="book transport")
    _actor(book)
    book.add_argument("--vehicle", required=True, help="vehicle ref, e.g. VEH-ABC123")
    book.add_argument("--owner", required=True, help="booking owner ref")
    book.add_argument("--starts-at", required=True, help="ISO datetime with timezone")
    book.add_argument("--ends-at", required=True, help="ISO datetime with timezone")
    book.add_argument("--purpose", required=True, choices=transport.PURPOSES)
    book.add_argument("--horse", action="append", required=True,
                      help="horse ref; repeatable")
    book.add_argument("--driver", help="yard username with manager/instructor role")
    book.add_argument("--external-driver", help="named external driver")
    book.add_argument("--hire-box", action="append", default=[],
                      help="hire box ref; repeatable")
