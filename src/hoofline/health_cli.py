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
