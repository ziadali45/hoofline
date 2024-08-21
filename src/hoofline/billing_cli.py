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


def _invoice_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    invoice = sub.add_parser("invoice", help="invoices and lines")
    commands = invoice.add_subparsers(dest="invoice_command", required=True)
    generate = commands.add_parser("generate", help="generate monthly livery invoice")
    _actor(generate)
    generate.add_argument("--owner-id", type=int, required=True)
    generate.add_argument("--contract-id", type=int)
    generate.add_argument("--period-start", required=True)
    generate.add_argument("--period-end", required=True)
    generate.add_argument("--monthly-cents", type=int)
    generate.add_argument("--price-code")
    generate.add_argument("--tax-bp", type=int, default=0)
    generate.add_argument("--code", default="LIVERY")
    generate.add_argument("--terms-days", type=int)
    create = commands.add_parser("create", help="create a manual draft invoice")
    _actor(create)
    create.add_argument("--owner-id", type=int, required=True)
    create.add_argument("--contract-id", type=int)
    create.add_argument("--period-start", required=True)
    create.add_argument("--period-end", required=True)
    create.add_argument("--terms-days", type=int)
    create.add_argument(
        "--line", action="append", required=True,
        help="CODE:QTY_X100:UNIT_CENTS:TAX_BP:DISCOUNT_BP:DESCRIPTION",
    )
    show = commands.add_parser("show", help="show one invoice with lines")
    show.add_argument("ref")
    listing = commands.add_parser("list", help="list invoices")
    listing.add_argument("--owner-id", type=int)
    listing.add_argument("--contract-id", type=int)
    listing.add_argument("--status", choices=INVOICE_STATUSES)
    listing.add_argument("--kind", choices=INVOICE_KINDS)
    _page(listing, "period_start")


def _invoice_action_commands(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    issue = commands.add_parser("issue", help="issue a draft invoice")
    _actor(issue)
    issue.add_argument("ref")
    issue.add_argument("--issued-on", required=True)
    issue.add_argument("--terms-days", type=int)
    void = commands.add_parser("void", help="void a draft or unpaid invoice")
    _actor(void)
    void.add_argument("ref")
    void.add_argument("--reason", required=True)
    void.add_argument("--voided-on", required=True)
    add_line = commands.add_parser("add-line", help="add a line to a draft")
    _actor(add_line)
    add_line.add_argument("ref")
    add_line.add_argument("--code", required=True)
    add_line.add_argument("--description", required=True)
    add_line.add_argument("--qty-x100", type=int, required=True)
    add_line.add_argument("--unit-cents", type=int, required=True)
    add_line.add_argument("--tax-bp", type=int, default=0)
    add_line.add_argument("--discount-bp", type=int, default=0)
    add_line.add_argument("--contract-id", type=int)
    add_price = commands.add_parser("add-price-line", help="add a priced line to a draft")
    _actor(add_price)
    add_price.add_argument("ref")
    add_price.add_argument("--code", required=True)
    add_price.add_argument("--qty-x100", type=int, required=True)
    add_price.add_argument("--on", required=True, help="price date YYYY-MM-DD")
    add_price.add_argument("--discount-bp", type=int, default=0)
    add_price.add_argument("--description")
