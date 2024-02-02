"""Append-only audit chain: every mutation, hash-linked to the last.

Each entry hashes its own fields together with the previous entry's
hash, so editing or deleting history breaks every later link and is
detected by :func:`verify_chain`. Entries are written inside the same
transaction as the mutation they describe.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3

from hoofline.records import utc_now_iso
from hoofline.validation import require_actor, require_text

GENESIS_HASH = "0" * 64


def _entry_hash(
    prev_hash: str,
    at: str,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    detail_json: str,
) -> str:
    material = "|".join([prev_hash, at, actor, action, entity_type, entity_id, detail_json])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def append_audit(
    conn: sqlite3.Connection,
    *,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    detail: dict[str, object] | None = None,
    at: str | None = None,
) -> str:
    """Append one entry inside ``conn``'s transaction; returns its hash."""
    who = require_actor(actor)
    stamp = at or utc_now_iso()
    detail_json = json.dumps(detail or {}, sort_keys=True)
    row = conn.execute("SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    prev_hash = str(row[0]) if row else GENESIS_HASH
    entry_hash = _entry_hash(
        prev_hash,
        stamp,
        who,
        require_text(action, "action"),
        require_text(entity_type, "entity type"),
        str(entity_id),
        detail_json,
    )
    conn.execute(
        "INSERT INTO audit_log"
        " (at, actor, action, entity_type, entity_id, detail_json, prev_hash, entry_hash)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (stamp, who, action, entity_type, str(entity_id), detail_json, prev_hash, entry_hash),
    )
    return entry_hash


def verify_chain(rows: list[dict[str, object]]) -> bool:
    """True when every row links to and hashes from its predecessor."""
    prev_hash = GENESIS_HASH
    for row in rows:
        expected = _entry_hash(
            prev_hash,
            str(row["at"]),
            str(row["actor"]),
            str(row["action"]),
            str(row["entity_type"]),
            str(row["entity_id"]),
            str(row["detail_json"]),
        )
        if row["prev_hash"] != prev_hash or row["entry_hash"] != expected:
            return False
        prev_hash = expected
    return True
