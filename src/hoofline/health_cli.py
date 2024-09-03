"""CLI parsers for professionals, visits, and health records.

Commands: ``pro``, ``visit``, ``vacc``, ``worm``, plus ``health
event|due|metrics`` nested under the existing top-level ``health``
command (bare ``health`` still prints the system health report).
Global flags precede the subcommand; ``--json`` mirrors text fields
exactly. Mutations require a non-blank ``--actor``; lists take
``--limit/--offset/--sort`` with allow-listed sort fields.
"""

from __future__ import annotations

import argparse

from hoofline import health_records as health


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def _page(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _due_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--today", help="YYYY-MM-DD (default: current UTC date)")
    parser.add_argument("--window-days", type=int, default=14)
    parser.add_argument("--horse-id", type=int)


def _add_pro_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    pro = sub.add_parser("pro", help="farriers, vets, dentists, physios")
    commands = pro.add_subparsers(dest="pro_command", required=True)
    add = commands.add_parser("add", help="add a professional")
    _actor(add)
    add.add_argument("--kind", required=True, choices=health.PRO_KINDS)
    add.add_argument("--name", required=True)
    add.add_argument("--practice")
    add.add_argument("--phone")
    add.add_argument("--email")
    show = commands.add_parser("show", help="show one professional")
    show.add_argument("ref")
    listing = commands.add_parser("list", help="list professionals")
    listing.add_argument("--kind", choices=health.PRO_KINDS)
    listing.add_argument("--status", choices=health.PRO_STATUSES)
    _page(listing, "name")
    update = commands.add_parser("update", help="update a professional")
    _actor(update)
    update.add_argument("ref")
    update.add_argument("--name")
    update.add_argument("--practice")
    update.add_argument("--phone")
    update.add_argument("--email")
    archive = commands.add_parser("archive", help="archive a professional")
    _actor(archive)
    archive.add_argument("ref")
