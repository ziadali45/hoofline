"""Audit log queries, verification, and export (migration 84).
Chain verified from genesis, first broken id reported. Export is
JSON lines with hashes, recorded (``EXP-``) and audited itself."""

from __future__ import annotations

import json

from hoofline.access_common import audit, paged
from hoofline.errors import NotFoundError, ValidationError
from hoofline.records import Page, new_reference, utc_now_iso
from hoofline.store import AUDIT_FIELDS, GENESIS_HASH, Store, entry_hash_for, first_broken_id
from hoofline.validation import optional_text, parse_iso_date, require_actor, require_int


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


def export_audit(
    store: Store, *, actor: str, entity_type: str | None = None,
    entity_id: str | None = None, filter_actor: str | None = None,
    since: str | None = None, until: str | None = None,
) -> dict[str, object]:  # fmt: skip
    """Export filtered entries as JSON lines; record and audit it."""
    who, stamp = require_actor(actor), utc_now_iso()
    filters: dict[str, object] = {}
    parts: list[str] = []
    params: list[object] = []
    for column, value in (
        ("entity_type", entity_type),
        ("entity_id", entity_id),
        ("actor", filter_actor),
    ):
        cleaned = optional_text(value, column, max_length=120)
        if cleaned is not None:
            parts.append(f"{column} = ?")
            params.append(cleaned)
            filters[column] = cleaned
    for label, value, op in (("since", since, ">="), ("until", until, "<=")):
        if value is not None:
            parts.append(f"substr(at, 1, 10) {op} ?")
            params.append(parse_iso_date(value, label))
            filters[label] = value
    clause = f" WHERE {' AND '.join(parts)}" if parts else ""
    rows = store.query(f"SELECT * FROM audit_log{clause} ORDER BY id", tuple(params))
    lines = [json.dumps(row, sort_keys=True) for row in rows]
    ref = new_reference("EXP")
    head = str(rows[-1]["entry_hash"]) if rows else GENESIS_HASH
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO audit_exports (ref, actor, filter_json, row_count,"
            " first_entry_id, last_entry_id, chain_head_hash,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ref, who, json.dumps(filters, sort_keys=True), len(rows),
             rows[0]["id"] if rows else None, rows[-1]["id"] if rows else None,
             head, stamp, who, stamp, who),
        )  # fmt: skip
        audit(conn, who, "audit.export", "audit_export", ref, {"rows": len(rows)}, stamp)
    return {"ref": ref, "rows": len(rows), "filters": filters,
            "chain_head_hash": head, "lines": lines}  # fmt: skip


def verify_export(lines: list[str]) -> dict[str, object]:
    """Recompute each exported row's hash and consecutive linkage."""
    previous: dict[str, object] | None = None
    for number, line in enumerate(lines, start=1):
        try:
            row = json.loads(line)
            fields = tuple(str(row[field]) for field in AUDIT_FIELDS)
            expected = entry_hash_for(str(row["prev_hash"]), fields)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValidationError("export line is malformed", detail=f"line {number}") from exc
        if row["entry_hash"] != expected:
            return {"ok": False, "entries": len(lines), "first_broken_id": row.get("id")}
        consecutive = previous is not None and int(str(row["id"])) == int(str(previous["id"])) + 1
        if consecutive and previous is not None and row["prev_hash"] != previous["entry_hash"]:
            return {"ok": False, "entries": len(lines), "first_broken_id": row["id"]}
        previous = row
    return {"ok": True, "entries": len(lines), "first_broken_id": None}
