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

from hoofline.errors import ConflictError, ValidationError
from hoofline.notify_common import (
    CHANNELS,
    EVENTS,
    STATUSES,
    audit,
    dedupe_key,
    fetch,
    notification_view,
    rule_code,
    stamp,
)
from hoofline.records import Page, filtered_page, new_reference
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_text,
)


def due_stamp(value: str) -> str:
    """Validate a due date (``YYYY-MM-DD``) or UTC datetime."""
    cleaned = require_text(value, "due_at", max_length=40)
    return (
        parse_iso_date(cleaned, "due_at")
        if len(cleaned) == 10
        else parse_iso_datetime(cleaned, "due_at")
    )


def insert_notification(
    conn: sqlite3.Connection,
    *,
    actor: str,
    rule: dict[str, object],
    cand: dict[str, str],
    key: str,
    at: str,
    ignore_collision: bool,
) -> dict[str, object] | None:
    """Insert one queued notification inside ``conn``'s transaction."""
    clash = conn.execute("SELECT ref FROM notifications WHERE dedupe_key = ?", (key,)).fetchone()
    if clash is not None:
        if ignore_collision:
            return None
        raise ConflictError(
            "notification already queued for this dedupe key", detail=f"{key} -> {clash[0]}"
        )
    ref = new_reference("NTF")
    conn.execute(
        "INSERT INTO notifications (ref, rule_code, event, channel, entity_type,"
        " entity_id, recipient, subject, body, due_at, status, dedupe_key,"
        " created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?)",
        (
            ref,
            rule["code"],
            rule["event"],
            rule["channel"],
            cand["entity_type"],
            cand["entity_id"],
            cand["recipient"],
            cand["subject"],
            cand["body"],
            cand["due_date"],
            key,
            at,
            actor,
            at,
            actor,
        ),
    )
    return fetch(conn, "notification", ref)


def queue_notification(
    store: Store,
    *,
    actor: str,
    rule: str,
    entity_type: str,
    entity_id: str,
    recipient: str,
    subject: str,
    body: str,
    due_at: str,
    dedupe: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Queue one notification by hand under an enabled rule.

    The dedupe key defaults to ``rule|entity|due_date``; an explicit
    key is validated the same way. A collision conflicts loudly --
    the existing notification is named, never silently returned.
    """
    who, clean_rule, moment = require_actor(actor), rule_code(rule), stamp(at)
    clean_entity = require_text(entity_type, "entity_type", max_length=40)
    clean_id = require_text(entity_id, "entity_id", max_length=80)
    clean_recipient = require_text(recipient, "recipient", max_length=254)
    clean_subject = require_text(subject, "subject", max_length=200)
    clean_body = require_text(body, "body", max_length=4000)
    clean_due = due_stamp(due_at)
    key = (
        require_text(dedupe, "dedupe_key", max_length=200)
        if dedupe is not None
        else dedupe_key(clean_rule, clean_entity, clean_id, clean_due[:10])
    )
    if key.count("|") != 3:
        raise ValidationError("dedupe_key must be rule|entity|id|due_date", detail=key)
    with store.transaction() as conn:
        rule_row = fetch(conn, "rule", clean_rule)
        if not int(str(rule_row["enabled"])):
            raise ConflictError("rule is disabled; enable it before queueing", detail=clean_rule)
        cand = {
            "entity_type": clean_entity,
            "entity_id": clean_id,
            "recipient": clean_recipient,
            "subject": clean_subject,
            "body": clean_body,
            "due_date": clean_due,
        }
        row = insert_notification(
            conn, actor=who, rule=rule_row, cand=cand, key=key, at=moment, ignore_collision=False
        )
        assert row is not None
        audit(
            conn,
            who,
            "notify.queue",
            str(row["ref"]),
            {"rule": clean_rule, "dedupe_key": key, "channel": str(row["channel"])},
            moment,
        )
    return notification_view(row)


def get_notification(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return notification_view(
            fetch(conn, "notification", require_text(ref, "ref", max_length=20))
        )


_SORTS = {
    "due_at": "due_at",
    "created_at": "created_at",
    "status": "status",
    "ref": "ref",
    "recipient": "recipient",
}


def list_notifications(
    store: Store,
    *,
    page: Page,
    sort: str = "due_at",
    status: str | None = None,
    channel: str | None = None,
    event: str | None = None,
    rule: str | None = None,
    entity_type: str | None = None,
) -> dict[str, object]:
    """Paged notifications; exact filters, allow-list sort."""
    clauses: list[str] = []
    params: list[object] = []
    for column, value, choices in (
        ("status", status, STATUSES),
        ("channel", channel, CHANNELS),
        ("event", event, EVENTS),
    ):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(require_choice(value, column, choices))
    if rule is not None:
        clauses.append("rule_code = ?")
        params.append(rule_code(rule))
    if entity_type is not None:
        clauses.append("entity_type = ?")
        params.append(require_text(entity_type, "entity_type", max_length=40))
    return filtered_page(
        store,
        table="notifications",
        clauses=clauses,
        params=params,
        page=page,
        sort=sort,
        sorts=_SORTS,
        view=notification_view,
    )
