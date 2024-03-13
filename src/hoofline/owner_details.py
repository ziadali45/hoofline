"""Owner detail records: contacts, addresses, emergency, notes.

Contacts carry exactly one primary per channel per owner: the first
contact on a channel must be primary, a second primary is a conflict
(use set-primary to swap), and removing the primary while others
remain is a conflict. Archived owners reject all detail mutations.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.owners import audit_owner, ensure_mutable, fetch_owner, get_owner
from hoofline.records import Page, page_of, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    MAX_NAME,
    optional_text,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_country,
    require_email,
    require_int,
    require_phone,
    require_text,
)

CHANNELS = ("email", "phone")
ADDRESS_LABELS = ("home", "billing", "yard", "other")
_CONTACT_COLS = "id, owner_id, channel, value, label, is_primary, verified_at, created_at"


def _owner_for_write(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    owner = fetch_owner(conn, ref)
    ensure_mutable(owner)
    return owner


def _bool_row(row: dict[str, object], field: str) -> dict[str, object]:
    row[field] = bool(row[field])
    return row
