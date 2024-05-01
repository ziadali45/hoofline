"""Owner CLI group: ``hoofline owner ...`` (see docs/owners.md).

Global ``--db``/``--json`` come before ``owner``. Every mutation
requires ``--actor``; boolean choices such as ``--primary`` /
``--no-primary`` must be stated explicitly, never assumed.
"""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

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
if TYPE_CHECKING:
    SubParsers = argparse._SubParsersAction[argparse.ArgumentParser]


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is making this change")


def _ref(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("ref", help="owner reference, e.g. OWN-ABC123")


def _page(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--limit", type=int, default=50, help="page size 1-500")
    parser.add_argument("--offset", type=int, default=0, help="rows to skip")


def _core_commands(sub: SubParsers) -> None:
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
    listing.add_argument(
        "--sort", default="display_name", help=f"one of {', '.join(SORTS)}, prefix - for descending"
    )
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


def _detail_commands(sub: SubParsers) -> None:
    contact = sub.add_parser("contact", help="owner contacts").add_subparsers(
        dest="contact_command", required=True
    )
    c_add = contact.add_parser("add", help="add an email/phone contact")
    _ref(c_add)
    _actor(c_add)
    c_add.add_argument("--channel", required=True, choices=CHANNELS)
    c_add.add_argument("--value", required=True)
    c_add.add_argument(
        "--primary",
        action=argparse.BooleanOptionalAction,
        required=True,
        help="state --primary or --no-primary explicitly",
    )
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
        dest="address_command", required=True
    )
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


def _more_detail_commands(sub: SubParsers) -> None:
    emergency = sub.add_parser("emergency", help="emergency contacts").add_subparsers(
        dest="emergency_command", required=True
    )
    e_add = emergency.add_parser("add", help="add an emergency contact")
    _ref(e_add)
    _actor(e_add)
    e_add.add_argument("--name", required=True)
    e_add.add_argument("--relation", required=True)
    e_add.add_argument("--phone", required=True)
    e_add.add_argument("--priority", required=True, type=int)
    _ref(emergency.add_parser("list", help="list emergency contacts"))
    e_rm = emergency.add_parser("remove", help="remove an emergency contact")
    _ref(e_rm)
    e_rm.add_argument("emergency_id", type=int)
    _actor(e_rm)
    note = sub.add_parser("note", help="owner notes").add_subparsers(
        dest="note_command", required=True
    )
    n_add = note.add_parser("add", help="append a note")
    _ref(n_add)
    _actor(n_add)
    n_add.add_argument("--body", required=True)
    n_add.add_argument(
        "--pinned",
        action=argparse.BooleanOptionalAction,
        required=True,
        help="state --pinned or --no-pinned explicitly",
    )
    n_list = note.add_parser("list", help="list notes, pinned first")
    _ref(n_list)
    _page(n_list)


def add_owner_commands(sub: SubParsers) -> None:
    """Register the ``owner`` group on the top-level subparsers."""
    owner = sub.add_parser("owner", help="owners and contacts").add_subparsers(
        dest="owner_command", required=True
    )
    _core_commands(owner)
    _detail_commands(owner)
    _more_detail_commands(owner)


def _owner_text(owner: dict[str, object]) -> str:
    parts = [f"{owner['ref']} {owner['display_name']} ({owner['kind']}, {owner['status']})"]
    for field in ("legal_name", "email", "phone"):
        if owner.get(field):
            parts.append(f"{field}={owner[field]}")
    return " ".join(parts)


def _rows_text(title: str, rows: list[dict[str, object]]) -> str:
    lines = [f"{title}: {len(rows)}"]
    for row in rows:
        lines.append("  " + " ".join(f"{k}={v}" for k, v in row.items() if v is not None))
    return "\n".join(lines)


_TRANSITION_TARGETS = {
    "activate": "active",
    "reactivate": "active",
    "suspend": "suspended",
    "archive": "archived",
}


def _handle_core(args: argparse.Namespace, store: Store) -> Result | None:
    cmd = args.owner_command
    if cmd == "add":
        owner = add_owner(
            store,
            actor=args.actor,
            kind=args.kind,
            display_name=args.display_name,
            legal_name=args.legal_name,
            email=args.email,
            phone=args.phone,
            status=args.status,
        )
        return owner, _owner_text(owner), 0
    if cmd == "show":
        owner = get_owner(store, args.ref)
        contacts = list_contacts(store, args.ref)
        addresses = list_addresses(store, args.ref)
        emergency = list_emergency(store, args.ref)
        profile: dict[str, object] = {
            **owner,
            "contacts": contacts,
            "addresses": addresses,
            "emergency_contacts": emergency,
            "notes": list_notes(store, args.ref),
        }
        text = "\n".join(
            [
                _owner_text(owner),
                _rows_text("contacts", contacts),
                _rows_text("addresses", addresses),
                _rows_text("emergency_contacts", emergency),
            ]
        )
        return profile, text, 0
    if cmd == "list":
        page = list_owners(
            store,
            status=args.status,
            kind=args.kind,
            search=args.search,
            sort=args.sort,
            page=Page(limit=args.limit, offset=args.offset),
        )
        items = page["items"]
        lines = [_owner_text(r) for r in items] if isinstance(items, list) else []
        return page, "\n".join(lines) or "no owners", 0
    if cmd == "update":
        owner = update_owner(
            store,
            actor=args.actor,
            ref=args.ref,
            display_name=args.display_name,
            legal_name=args.legal_name,
            email=args.email,
            phone=args.phone,
            clear_email=args.clear_email,
            clear_phone=args.clear_phone,
        )
        return owner, _owner_text(owner), 0
    if cmd in _TRANSITION_TARGETS:
        owner = transition_owner(
            store,
            actor=args.actor,
            ref=args.ref,
            to_status=_TRANSITION_TARGETS[cmd],
            reason=args.reason,
        )
        return owner, _owner_text(owner), 0
    return None


def _one(title: str, row: dict[str, object]) -> Result:
    return row, _rows_text(title, [row]), 0


def _many(title: str, rows: list[dict[str, object]]) -> Result:
    return {"items": rows, "total": len(rows)}, _rows_text(title, rows), 0


def _handle_details(args: argparse.Namespace, store: Store) -> Result:
    cmd = args.owner_command
    if cmd == "contact":
        if args.contact_command == "add":
            return _one(
                "contact",
                add_contact(
                    store,
                    actor=args.actor,
                    ref=args.ref,
                    channel=args.channel,
                    value=args.value,
                    is_primary=args.primary,
                    label=args.label,
                    verified_at=args.verified_at,
                ),
            )
        if args.contact_command == "list":
            return _many("contacts", list_contacts(store, args.ref, args.channel))
        if args.contact_command == "set-primary":
            return _one(
                "contact",
                set_primary_contact(
                    store, actor=args.actor, ref=args.ref, contact_id=args.contact_id
                ),
            )
        return _one(
            "removed contact",
            remove_contact(store, actor=args.actor, ref=args.ref, contact_id=args.contact_id),
        )
    if cmd == "address":
        if args.address_command == "add":
            return _one(
                "address",
                add_address(
                    store,
                    actor=args.actor,
                    ref=args.ref,
                    label=args.label,
                    line1=args.line1,
                    line2=args.line2,
                    city=args.city,
                    region=args.region,
                    postcode=args.postcode,
                    country=args.country,
                ),
            )
        if args.address_command == "list":
            return _many("addresses", list_addresses(store, args.ref))
        return _one(
            "removed address",
            remove_address(store, actor=args.actor, ref=args.ref, address_id=args.address_id),
        )
    if cmd == "emergency":
        if args.emergency_command == "add":
            return _one(
                "emergency contact",
                add_emergency(
                    store,
                    actor=args.actor,
                    ref=args.ref,
                    name=args.name,
                    relation=args.relation,
                    phone=args.phone,
                    priority=args.priority,
                ),
            )
        if args.emergency_command == "list":
            return _many("emergency contacts", list_emergency(store, args.ref))
        return _one(
            "removed emergency contact",
            remove_emergency(store, actor=args.actor, ref=args.ref, emergency_id=args.emergency_id),
        )
    if args.note_command == "add":
        return _one(
            "note",
            add_note(store, actor=args.actor, ref=args.ref, body=args.body, pinned=args.pinned),
        )
    page = list_notes(store, args.ref, Page(limit=args.limit, offset=args.offset))
    items = page["items"]
    rows = items if isinstance(items, list) else []
    return page, _rows_text("notes", rows), 0


def handle_owner(args: argparse.Namespace, store: Store) -> Result:
    """Dispatch one parsed ``owner`` command against an open store."""
    core = _handle_core(args, store)
    return core if core is not None else _handle_details(args, store)
