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
