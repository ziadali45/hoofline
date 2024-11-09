"""CLI parser for livery contracts (``contract`` command group).

Global flags precede the subcommand: ``hoofline --db yard.db --json
contract list``. Text output mirrors the JSON fields exactly (see
:func:`hoofline.yard_cli.render_payload`); money stays in USD cents.
Mutations require ``--actor``. Handlers live in
:mod:`hoofline.livery_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import livery
from hoofline.contract_changes import FIELDS
from hoofline.contract_documents import KINDS as DOCUMENT_KINDS


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def _page(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _ref(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("ref", help="contract reference, e.g. CON-ABC123")


def add_contract_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register ``contract`` on the foundation parser."""
    contract = sub.add_parser("contract", help="livery contracts")
    commands = contract.add_subparsers(dest="contract_command", required=True)
    create = commands.add_parser("create", help="create a draft contract")
    _actor(create)
    create.add_argument("--horse", required=True, help="horse ref HRS-...")
    create.add_argument("--owner", required=True, help="owner ref OWN-...")
    create.add_argument("--package", required=True, choices=livery.PACKAGES)
    create.add_argument("--monthly-cents", type=int, required=True)
    create.add_argument("--starts-on", required=True, help="YYYY-MM-DD")
    create.add_argument("--ends-on", help="YYYY-MM-DD")
    create.add_argument("--notice-days", type=int, required=True)
    show = commands.add_parser("show", help="show one contract")
    _ref(show)
    listing = commands.add_parser("list", help="list contracts")
    listing.add_argument("--status", choices=livery.STATUSES)
    listing.add_argument("--package", choices=livery.PACKAGES)
    listing.add_argument("--horse", help="horse ref filter")
    listing.add_argument("--owner", help="owner ref filter")
    _page(listing, "starts_on")
    _add_lifecycle(commands)
    _add_children(commands)
