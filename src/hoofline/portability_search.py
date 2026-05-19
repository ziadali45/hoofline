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
from hoofline.portability_common import (
    ENTITY_TABLES,
    ENTITY_TYPES,
    audit,
    normalize_tokens,
    search_view,
)
from hoofline.records import Page, page_of, require_sort, stamp, total
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_text

_SORTS = {
    "title": "title",
    "entity_ref": "entity_ref",
    "entity_type": "entity_type",
    "indexed_at": "updated_at",
}


def _entry(entity_type: str, row: dict[str, object]) -> tuple[str, str, str]:
    """``(entity_ref, title, token body)`` for one source row."""
    ref = str(row["ref"])
    if entity_type == "owner":
        title = str(row["display_name"])
        body = normalize_tokens(
            ref,
            title,
            row.get("legal_name"),
            row.get("email"),
            row.get("phone"),
            row["kind"],
            row["status"],
        )
    else:
        title = str(row["name"])
        body = normalize_tokens(
            ref, title, row["breed"], row["colour"], row["sex"], row["status"], row["birth_date"]
        )
    return ref, title, body


def index_row(
    conn: sqlite3.Connection, entity_type: str, row: dict[str, object], actor: str, at: str
) -> None:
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
        (entity_type, ref, title, body, at, actor, at, actor),
    )


def rebuild_search_index(store: Store, *, actor: str, at: str | None = None) -> dict[str, object]:
    """Replace the whole index from owners/horses, audited."""
    who, when = require_actor(actor), stamp(at)
    counts: dict[str, int] = {}
    with store.transaction() as conn:
        conn.execute("DELETE FROM search_index_entries")
        for entity_type, table in ENTITY_TABLES.items():
            rows = conn.execute(f"SELECT * FROM {table} ORDER BY ref").fetchall()
            for row in rows:
                index_row(conn, entity_type, dict(row), who, when)
            counts[entity_type] = len(rows)
        audit(
            conn,
            who,
            "data.search.rebuild",
            "search_index",
            {"owners": counts["owner"], "horses": counts["horse"]},
            when,
        )
    return {
        "owners": counts["owner"],
        "horses": counts["horse"],
        "entries": sum(counts.values()),
        "rebuilt_at": when,
        "rebuilt_by": who,
    }


def search_index(
    store: Store,
    query: str,
    *,
    entity_type: str | None = None,
    page: Page | None = None,
    sort: str = "title",
) -> dict[str, object]:
    """Token-AND search; exact ref matches rank first."""
    tokens = normalize_tokens(require_text(query, "query", max_length=200)).split()
    if not tokens:
        raise ValidationError("query must contain a searchable token", detail=query)
    field, descending = require_sort(sort, tuple(_SORTS))
    clauses = ["body LIKE ? ESCAPE '\\'" for _ in tokens]
    params: list[object] = [f"%{token}%" for token in tokens]
    if entity_type is not None:
        clauses.append("entity_type = ?")
        params.append(require_choice(entity_type, "entity_type", ENTITY_TYPES))
    where = f"search_index_entries WHERE {' AND '.join(clauses)}"
    chosen = page or Page()
    rows = store.query(
        f"SELECT * FROM {where}"
        " ORDER BY CASE WHEN lower(entity_ref) = ? THEN 0 ELSE 1 END,"
        f" {_SORTS[field]} {'DESC' if descending else 'ASC'},"
        " entity_ref LIMIT ? OFFSET ?",
        (*params, query.strip().lower(), chosen.limit, chosen.offset),
    )
    return {
        "query": query,
        "tokens": tokens,
        **page_of([search_view(row) for row in rows], total(store, where, tuple(params)), chosen),
    }
