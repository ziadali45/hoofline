"""Owner CLI group: ``hoofline owner ...`` (see docs/owners.md).

Global ``--db``/``--json`` come before ``owner``. Every mutation
requires ``--actor``; boolean choices such as ``--primary`` /
``--no-primary`` must be stated explicitly, never assumed.
"""

from __future__ import annotations

import argparse

from hoofline.owner_details import (
    ADDRESS_LABELS,
    CHANNELS,
    add_address,
    add_contact,
    add_emergency,
    add_note,
    list_addresses,
    list_contacts,
    list_emergency,
    list_notes,
    remove_address,
    remove_contact,
    remove_emergency,
    set_primary_contact,
)
from hoofline.owners import (
    ADD_STATUSES,
    KINDS,
    SORTS,
    STATUSES,
    add_owner,
    get_owner,
    list_owners,
    transition_owner,
    update_owner,
)
from hoofline.records import Page
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is making this change")


def _ref(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("ref", help="owner reference, e.g. OWN-ABC123")


def _page(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--limit", type=int, default=50, help="page size 1-500")
    parser.add_argument("--offset", type=int, default=0, help="rows to skip")


def _core_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    add = sub.add_parser("add", help="create an owner")
    _actor(add)
    add.add_argument("--kind", required=True, choices=KINDS)
    add.add_argument("--display-name", required=True)
    add.add_argument("--legal-name", help="required for business, forbidden for person")
    add.add_argument("--email")
    add.add_argument("--phone", help="E.164-ish, e.g. +442071234567")
    add.add_argument("--status", required=True, choices=ADD_STATUSES)
    show = sub.add_parser("show", help="show one owner with all details")
    _ref(show)
    listing = sub.add_parser("list", help="list owners")
    listing.add_argument("--status", choices=STATUSES)
    listing.add_argument("--kind", choices=KINDS)
    listing.add_argument("--search", help="match name, email, or ref")
    listing.add_argument("--sort", default="display_name",
                         help=f"one of {', '.join(SORTS)}, prefix - for descending")
    _page(listing)
    update = sub.add_parser("update", help="update named fields")
    _ref(update)
    _actor(update)
    update.add_argument("--display-name")
    update.add_argument("--legal-name")
    update.add_argument("--email")
    update.add_argument("--phone")
    update.add_argument("--clear-email", action="store_true")
    update.add_argument("--clear-phone", action="store_true")
    for verb, help_text in (
        ("activate", "prospect or suspended to active"),
        ("reactivate", "suspended (or prospect) back to active"),
        ("suspend", "active to suspended"),
        ("archive", "active or suspended to archived (terminal)"),
    ):
        cmd = sub.add_parser(verb, help=help_text)
        _ref(cmd)
        _actor(cmd)
        cmd.add_argument("--reason", help="recorded in the audit entry")


def _detail_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    contact = sub.add_parser("contact", help="owner contacts").add_subparsers(
        dest="contact_command", required=True)
    c_add = contact.add_parser("add", help="add an email/phone contact")
    _ref(c_add)
    _actor(c_add)
    c_add.add_argument("--channel", required=True, choices=CHANNELS)
    c_add.add_argument("--value", required=True)
    c_add.add_argument("--primary", action=argparse.BooleanOptionalAction, required=True,
                       help="state --primary or --no-primary explicitly")
    c_add.add_argument("--label")
    c_add.add_argument("--verified-at", help="ISO datetime with timezone")
    c_list = contact.add_parser("list", help="list contacts")
    _ref(c_list)
    c_list.add_argument("--channel", choices=CHANNELS)
    for verb in ("set-primary", "remove"):
        cmd = contact.add_parser(verb, help=f"{verb} a contact by id")
        _ref(cmd)
        cmd.add_argument("contact_id", type=int)
        _actor(cmd)
    address = sub.add_parser("address", help="owner addresses").add_subparsers(
        dest="address_command", required=True)
    a_add = address.add_parser("add", help="add an address")
    _ref(a_add)
    _actor(a_add)
    a_add.add_argument("--label", required=True, choices=ADDRESS_LABELS)
    a_add.add_argument("--line1", required=True)
    a_add.add_argument("--line2")
    a_add.add_argument("--city", required=True)
    a_add.add_argument("--region")
    a_add.add_argument("--postcode", required=True)
    a_add.add_argument("--country", required=True, help="ISO-2 code, e.g. GB")
    _ref(address.add_parser("list", help="list addresses"))
    a_rm = address.add_parser("remove", help="remove an address by id")
    _ref(a_rm)
    a_rm.add_argument("address_id", type=int)
    _actor(a_rm)
