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


def _add_lifecycle(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    for name, help_text in (
        ("activate", "activate a draft or suspended contract"),
        ("resume", "resume a suspended contract"),
    ):
        parser = commands.add_parser(name, help=help_text)
        _actor(parser)
        _ref(parser)
    for name, help_text in (
        ("suspend", "suspend an active contract (not billable)"),
        ("cancel", "cancel a draft contract"),
    ):
        parser = commands.add_parser(name, help=help_text)
        _actor(parser)
        _ref(parser)
        parser.add_argument("--reason", required=True)
    change = commands.add_parser("change", help="dated package/price change")
    _actor(change)
    _ref(change)
    change.add_argument("--field", required=True, choices=FIELDS)
    change.add_argument("--value", help="new value (omit with --clear for ends_on)")
    change.add_argument("--clear", action="store_true", help="clear ends_on")
    change.add_argument("--effective-on", required=True, help="YYYY-MM-DD")
    change.add_argument("--reason", required=True)
    notice = commands.add_parser("notice", help="give notice of termination")
    _actor(notice)
    _ref(notice)
    notice.add_argument("--termination-on", required=True, help="YYYY-MM-DD")
    notice.add_argument("--waive-notice", action="store_true")
    notice.add_argument("--reason")
    end = commands.add_parser("end", help="end a contract under notice")
    _actor(end)
    _ref(end)
    end.add_argument("--ended-on", required=True, help="YYYY-MM-DD")
    charge = commands.add_parser("charge", help="prorated charge for a period")
    _ref(charge)
    charge.add_argument("--from", dest="period_start", required=True, help="YYYY-MM-DD")
    charge.add_argument("--to", dest="period_end", required=True, help="YYYY-MM-DD")
    changes = commands.add_parser("changes", help="change history / apply due")
    change_commands = changes.add_subparsers(dest="changes_command", required=True)
    listing = change_commands.add_parser("list", help="list changes")
    _ref(listing)
    listing.add_argument("--status", choices=("pending", "applied", "superseded"))
    _page(listing, "effective_on")
    apply_due = change_commands.add_parser("apply-due", help="apply due changes")
    _actor(apply_due)
    apply_due.add_argument("--as-of", help="YYYY-MM-DD")
    commands.add_parser("metrics", help="aggregate livery metrics")


def _add_children(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    service = commands.add_parser("service", help="included extras")
    service_commands = service.add_subparsers(dest="service_command", required=True)
    add = service_commands.add_parser("add", help="add an extra line")
    _actor(add)
    _ref(add)
    add.add_argument("--code", required=True)
    add.add_argument("--description", required=True)
    add.add_argument("--qty", type=int, required=True)
    add.add_argument("--unit-cents", type=int, required=True)
    add.add_argument("--effective-from", required=True, help="YYYY-MM-DD")
    remove = service_commands.add_parser("remove", help="remove an extra")
    _actor(remove)
    _ref(remove)
    remove.add_argument("--code", required=True)
    remove.add_argument("--effective-to", required=True, help="YYYY-MM-DD")
    listing = service_commands.add_parser("list", help="list extras")
    _ref(listing)
    listing.add_argument("--status", choices=("active", "removed"))
    _page(listing, "code")
    _add_deposit(commands)
    _add_document(commands)


def _add_deposit(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    deposit = commands.add_parser("deposit", help="contract deposits")
    deposit_commands = deposit.add_subparsers(dest="deposit_command", required=True)
    hold = deposit_commands.add_parser("hold", help="hold a deposit")
    _actor(hold)
    _ref(hold)
    hold.add_argument("--amount-cents", type=int, required=True)
    hold.add_argument("--held-on", required=True, help="YYYY-MM-DD")
    deduct = deposit_commands.add_parser("deduct", help="itemize a deduction")
    _actor(deduct)
    deduct.add_argument("deposit_id", type=int)
    deduct.add_argument("--code", required=True)
    deduct.add_argument("--description", required=True)
    deduct.add_argument("--amount-cents", type=int, required=True)
    deduct.add_argument("--deducted-on", required=True, help="YYYY-MM-DD")
    give_back = deposit_commands.add_parser("return", help="return deposit money")
    _actor(give_back)
    give_back.add_argument("deposit_id", type=int)
    give_back.add_argument("--amount-cents", type=int, required=True)
    give_back.add_argument("--returned-on", required=True, help="YYYY-MM-DD")
    listing = deposit_commands.add_parser("list", help="list deposits")
    _ref(listing)
    listing.add_argument("--status", choices=("held", "part_returned", "returned"))
    _page(listing, "held_on")


def _add_document(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    document = commands.add_parser("document", help="contract documents")
    document_commands = document.add_subparsers(dest="document_command", required=True)
    add = document_commands.add_parser("add", help="register a document")
    _actor(add)
    _ref(add)
    add.add_argument("--kind", required=True, choices=DOCUMENT_KINDS)
    add.add_argument("--title", required=True)
    add.add_argument("--location", required=True)
    add.add_argument("--sha256")
    add.add_argument("--signed-on", help="YYYY-MM-DD")
    void = document_commands.add_parser("void", help="void a document")
    _actor(void)
    void.add_argument("document_id", type=int)
    void.add_argument("--reason", required=True)
    listing = document_commands.add_parser("list", help="list documents")
    _ref(listing)
    listing.add_argument("--status", choices=("recorded", "void"))
    _page(listing, "id")
