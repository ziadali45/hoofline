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
