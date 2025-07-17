"""Audit log queries, verification, and export (migration 84).
Chain verified from genesis, first broken id reported. Export is
JSON lines with hashes, recorded (``EXP-``) and audited itself."""

from __future__ import annotations

import json

from hoofline.access_common import paged
from hoofline.errors import NotFoundError
from hoofline.records import Page
from hoofline.store import Store, first_broken_id
from hoofline.validation import optional_text, parse_iso_date, require_int


def entry_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "at": str(row["at"]),
        "actor": str(row["actor"]),
        "action": str(row["action"]),
        "entity_type": str(row["entity_type"]),
        "entity_id": str(row["entity_id"]),
        "detail": json.loads(str(row["detail_json"])),
        "prev_hash": str(row["prev_hash"]),
        "entry_hash": str(row["entry_hash"]),
    }


def list_audit(
    store: Store, *, page: Page, sort: str = "-id", actor: str | None = None,
    action: str | None = None, entity_type: str | None = None,
    entity_id: str | None = None, since: str | None = None, until: str | None = None,
) -> dict[str, object]:  # fmt: skip
    filters: list[tuple[str, object]] = []
    for column, value in (
        ("actor", actor),
        ("action", action),
        ("entity_type", entity_type),
        ("entity_id", entity_id),
    ):
        cleaned = optional_text(value, column, max_length=120)
        if cleaned is not None:
            filters.append((column, cleaned))
    conditions: list[tuple[str, tuple[object, ...]]] = []
    if since is not None:
        conditions.append(("substr(at, 1, 10) >= ?", (parse_iso_date(since, "since"),)))
    if until is not None:
        conditions.append(("substr(at, 1, 10) <= ?", (parse_iso_date(until, "until"),)))
    columns = {"id": "id", "at": "at", "actor": "actor", "action": "action"}
    return paged(store, table="audit_log", filters=filters, sort=sort, columns=columns,
                 page=page, view=entry_view, conditions=conditions)  # fmt: skip


def get_audit_entry(store: Store, entry_id: int) -> dict[str, object]:
    clean_id = require_int(entry_id, "entry id", minimum=1)
    row = store.query_one("SELECT * FROM audit_log WHERE id = ?", (clean_id,))
    if row is None:
        raise NotFoundError("audit entry not found", detail=str(clean_id))
    return entry_view(row)


def verify_audit(store: Store) -> dict[str, object]:
    rows = store.query("SELECT * FROM audit_log ORDER BY id")
    broken = first_broken_id(rows)
    return {"ok": broken is None, "entries": len(rows), "first_broken_id": broken}
