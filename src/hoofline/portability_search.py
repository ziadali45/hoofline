"""Search index over owners and horses (migration 104).

Entries hold normalized lowercase tokens from the fields an
operator actually searches by -- ref, name, breed, colour, email,
phone, status -- so a query is a token-AND match with no FTS
dependency. Rebuild replaces the whole index in one transaction;
imports upsert the rows they create, so the index only goes stale
when source rows change outside portability, which health reports
as a warning with the missing/stale counts.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ValidationError
from hoofline.portability_common import ENTITY_TYPES, audit, normalize_tokens, search_view
from hoofline.records import Page, page_of, stamp, total
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_text

_SOURCES = {"owner": "owners", "horse": "horses"}
_SORTS = {"title": "title", "entity_ref": "entity_ref",
          "entity_type": "entity_type", "indexed_at": "updated_at"}


def _entry(entity_type: str, row: dict[str, object]) -> tuple[str, str, str]:
    """``(entity_ref, title, token body)`` for one source row."""
    ref = str(row["ref"])
    if entity_type == "owner":
        title = str(row["display_name"])
        body = normalize_tokens(ref, title, row.get("legal_name"),
                                row.get("email"), row.get("phone"),
                                row["kind"], row["status"])
    else:
        title = str(row["name"])
        body = normalize_tokens(ref, title, row["breed"], row["colour"],
                                row["sex"], row["status"], row["birth_date"])
    return ref, title, body


def index_row(conn: sqlite3.Connection, entity_type: str,
              row: dict[str, object], actor: str, at: str) -> None:
    """Upsert one source row into the index inside ``conn``."""
    require_choice(entity_type, "entity_type", ENTITY_TYPES)
    ref, title, body = _entry(entity_type, row)
    conn.execute(
        "INSERT INTO search_index_entries (entity_type, entity_ref, title,"
        " body, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (entity_type, entity_ref) DO UPDATE SET"
        " title = excluded.title, body = excluded.body,"
        " updated_at = excluded.updated_at, updated_by = excluded.updated_by",
        (entity_type, ref, title, body, at, actor, at, actor))
