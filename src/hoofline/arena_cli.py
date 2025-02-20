"""CLI parsers for ``arena`` commands.

Global flags precede the subcommand: ``hoofline --db yard.db
--json arena list``. Text output mirrors JSON fields exactly;
money stays in USD cents in both. Mutations require ``--actor``.
Handlers live in :mod:`hoofline.arena_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import arena


def _page_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def _add_arena_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    add = commands.add_parser("add", help="add an arena")
    _actor(add)
    add.add_argument("--name", required=True)
    add.add_argument("--surface", required=True, choices=arena.ARENA_SURFACES)
    add.add_argument("--indoor", action=argparse.BooleanOptionalAction, required=True)
    add.add_argument("--capacity-horses", type=int, required=True)
    listing = commands.add_parser("list", help="list arenas")
    listing.add_argument("--status", choices=arena.ARENA_STATUSES)
    listing.add_argument("--surface", choices=arena.ARENA_SURFACES)
    _page_args(listing, "name")
    show = commands.add_parser("show", help="show one arena")
    show.add_argument("ref")
    for name in ("maintenance", "reopen", "retire"):
        change = commands.add_parser(name, help=f"move arena: {name}")
        _actor(change)
        change.add_argument("ref")


def _add_rate_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    rate = commands.add_parser("rate", help="hourly rates by purpose")
    rate_commands = rate.add_subparsers(dest="rate_command", required=True)
    set_rate = rate_commands.add_parser("set", help="create or update a rate")
    _actor(set_rate)
    set_rate.add_argument("--arena", required=True, help="arena ref, e.g. ARE-ABC123")
    set_rate.add_argument("--purpose", required=True, choices=arena.BOOKING_PURPOSES)
    set_rate.add_argument("--hourly-cents", type=int, required=True)
    set_rate.add_argument("--tax-bp", type=int, required=True)
    listing = rate_commands.add_parser("list", help="list rates")
    listing.add_argument("--arena", help="arena ref filter")
    listing.add_argument("--purpose", choices=arena.BOOKING_PURPOSES)
    _page_args(listing, "purpose")


def _add_booking_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    book = commands.add_parser("book", help="hold or confirm an arena booking")
    _actor(book)
    book.add_argument("--arena", required=True, help="arena ref")
    book.add_argument("--owner", required=True, help="owner ref, e.g. OWN-ABC123")
    book.add_argument("--starts-at", required=True, help="ISO datetime with timezone")
    book.add_argument("--ends-at", required=True, help="ISO datetime with timezone")
    book.add_argument("--purpose", required=True, choices=arena.BOOKING_PURPOSES)
    book.add_argument("--riders", type=int, required=True)
    book.add_argument("--confirm", action="store_true", help="confirm instead of hold")
    book.add_argument("--notes")
    book.add_argument("--at", help="ISO datetime with timezone")
    listing = commands.add_parser("bookings", help="list arena bookings")
    listing.add_argument("--arena", help="arena ref filter")
    listing.add_argument("--owner", help="owner ref filter")
    listing.add_argument("--status", choices=arena.BOOKING_STATUSES)
    listing.add_argument("--purpose", choices=arena.BOOKING_PURPOSES)
    _page_args(listing, "starts_at")
    show = commands.add_parser("booking", help="show one booking")
    show.add_argument("ref")


def _add_booking_actions(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    for name in ("confirm", "complete"):
        action = commands.add_parser(name, help=f"{name} a booking")
        _actor(action)
        action.add_argument("ref")
        action.add_argument("--at", help="ISO datetime with timezone")
    cancel = commands.add_parser("cancel", help="cancel a booking")
    _actor(cancel)
    cancel.add_argument("ref")
    cancel.add_argument("--at", help="ISO datetime with timezone")
    cancel.add_argument("--reason")
    sweep = commands.add_parser("sweep-holds", help="expire holds past 48 hours")
    _actor(sweep)
    sweep.add_argument("--at", help="ISO datetime with timezone")


def _add_block_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    block = commands.add_parser("block", help="maintenance, event, closure blocks")
    block_commands = block.add_subparsers(dest="block_command", required=True)
    add = block_commands.add_parser("add", help="block an arena interval")
    _actor(add)
    add.add_argument("--arena", required=True, help="arena ref")
    add.add_argument("--starts-at", required=True, help="ISO datetime with timezone")
    add.add_argument("--ends-at", required=True, help="ISO datetime with timezone")
    add.add_argument("--kind", required=True, choices=arena.BLOCK_KINDS)
    add.add_argument("--reason", required=True)
    listing = block_commands.add_parser("list", help="list blocks")
    listing.add_argument("--arena", help="arena ref filter")
    listing.add_argument("--status", choices=arena.BLOCK_STATUSES)
    listing.add_argument("--kind", choices=arena.BLOCK_KINDS)
    _page_args(listing, "starts_at")
    show = block_commands.add_parser("show", help="show one block")
    show.add_argument("ref")
    cancel = block_commands.add_parser("cancel", help="cancel a block")
    _actor(cancel)
    cancel.add_argument("ref")
    cancel.add_argument("--reason")
