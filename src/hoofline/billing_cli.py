"""CLI parsers for pricing and billing commands.

Groups: ``price``, ``invoice``, ``payment``, ``credit``, and
``billing`` (statement, overdue sweep, late fees, metrics,
settings). Global flags precede the subcommand; text output
mirrors ``--json`` fields exactly, money stays in USD cents and
quantities in x100 in both. Mutations require ``--actor``.
Handlers live in :mod:`hoofline.billing_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline.billing import INVOICE_KINDS, INVOICE_STATUSES, PAYMENT_METHODS

BILLING_COMMANDS = ("price", "invoice", "payment", "credit", "billing")


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def _page(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _price_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    price = sub.add_parser("price", help="price list")
    commands = price.add_subparsers(dest="price_command", required=True)
    set_price = commands.add_parser("set", help="set a price version")
    _actor(set_price)
    set_price.add_argument("--code", required=True)
    set_price.add_argument("--description", required=True)
    set_price.add_argument("--unit-cents", type=int, required=True)
    set_price.add_argument("--tax-bp", type=int, required=True)
    set_price.add_argument("--effective-from", required=True)
    listing = commands.add_parser("list", help="list price versions")
    listing.add_argument("--code")
    listing.add_argument("--active", choices=("true", "false"))
    _page(listing, "code")
    show = commands.add_parser("show", help="price in force on a date")
    show.add_argument("code")
    show.add_argument("--on", required=True, help="yard date YYYY-MM-DD")
    deactivate = commands.add_parser("deactivate", help="retire a price version")
    _actor(deactivate)
    deactivate.add_argument("code")
    deactivate.add_argument("--effective-from", required=True)
