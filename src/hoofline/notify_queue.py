"""Queued notifications (migration 76): create, show, and list.

The sweep creates notifications in bulk; ``queue_notification`` is
the manual path for one message. Both go through
:func:`insert_notification`, which snapshots the rule's event and
channel and enforces the unique ``dedupe_key`` -- a collision is a
conflict on the manual path and a counted skip on the sweep path,
never a silent duplicate.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.notify_common import audit, dedupe_key, fetch, notification_view, rule_code, stamp
from hoofline.records import new_reference
from hoofline.store import Store
from hoofline.validation import parse_iso_date, parse_iso_datetime, require_actor, require_text


def due_stamp(value: str) -> str:
    """Validate a due date (``YYYY-MM-DD``) or UTC datetime."""
    cleaned = require_text(value, "due_at", max_length=40)
    return parse_iso_date(cleaned, "due_at") if len(cleaned) == 10 else \
        parse_iso_datetime(cleaned, "due_at")


def insert_notification(conn: sqlite3.Connection, *, actor: str, rule: dict[str, object],
                        entity_type: str, entity_id: str, recipient: str, subject: str,
                        body: str, due_at: str, key: str, at: str,
                        ignore_collision: bool) -> dict[str, object] | None:
    """Insert one queued notification inside ``conn``'s transaction."""
    clash = conn.execute(
        "SELECT ref FROM notifications WHERE dedupe_key = ?", (key,)).fetchone()
    if clash is not None:
        if ignore_collision:
            return None
        raise ConflictError("notification already queued for this dedupe key",
                            detail=f"{key} -> {clash[0]}")
    ref = new_reference("NTF")
    conn.execute(
        "INSERT INTO notifications (ref, rule_code, event, channel, entity_type,"
        " entity_id, recipient, subject, body, due_at, status, dedupe_key,"
        " created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?)",
        (ref, rule["code"], rule["event"], rule["channel"], entity_type, entity_id,
         recipient, subject, body, due_at, key, at, actor, at, actor))
    return fetch(conn, "notification", ref)
