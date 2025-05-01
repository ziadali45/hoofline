"""Notification rules (migration 75): what the sweep looks for.

A rule binds one event to one channel with a lead time in days.
``set_rule`` upserts by code in one ``BEGIN IMMEDIATE`` transaction;
disabling a rule stops new generation and suppresses its still-queued
notifications at send time, but never deletes history. Editing a rule
does not rewrite notifications already queued -- they snapshot the
event and channel they were created with.
"""

from __future__ import annotations

from hoofline.errors import ConflictError, ValidationError
from hoofline.lesson_common import paged, total
from hoofline.notify_common import (
    CHANNELS, EVENTS, MAX_LEAD_DAYS, audit, fetch, rule_code, rule_view, stamp,
)
from hoofline.records import Page, page_of
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_choice, require_int


def set_rule(store: Store, *, actor: str, code: str, event: str, channel: str,
             lead_days: int, enabled: bool = True,
             description: str | None = None, at: str | None = None) -> dict[str, object]:
    """Create or replace the rule ``code``; audited either way."""
    who, clean = require_actor(actor), rule_code(code)
    clean_event = require_choice(event, "event", EVENTS)
    clean_channel = require_choice(channel, "channel", CHANNELS)
    lead = require_int(lead_days, "lead_days", minimum=0, maximum=MAX_LEAD_DAYS)
    if not isinstance(enabled, bool):
        raise ValidationError("enabled must be a boolean", detail=repr(enabled))
    note = optional_text(description, "description", max_length=300)
    moment = stamp(at)
    with store.transaction() as conn:
        existing = conn.execute(
            "SELECT id FROM notification_rules WHERE code = ?", (clean,)).fetchone()
        if existing is None:
            conn.execute(
                "INSERT INTO notification_rules (code, event, channel, lead_days,"
                " enabled, description, created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (clean, clean_event, clean_channel, lead, int(enabled), note,
                 moment, who, moment, who))
            action = "notify.rule.create"
        else:
            conn.execute(
                "UPDATE notification_rules SET event = ?, channel = ?, lead_days = ?,"
                " enabled = ?, description = ?, updated_at = ?, updated_by = ?"
                " WHERE code = ?",
                (clean_event, clean_channel, lead, int(enabled), note, moment, who, clean))
            action = "notify.rule.update"
        audit(conn, who, action, clean,
              {"event": clean_event, "channel": clean_channel, "lead_days": lead,
               "enabled": enabled}, moment)
        row = fetch(conn, "rule", clean)
    return rule_view(row)


def get_rule(store: Store, code: str) -> dict[str, object]:
    with store.transaction() as conn:
        return rule_view(fetch(conn, "rule", rule_code(code)))


_SORTS = {"code": "code", "event": "event", "channel": "channel",
          "lead_days": "lead_days", "created_at": "created_at"}


def list_rules(store: Store, *, page: Page, sort: str = "code",
               event: str | None = None, channel: str | None = None,
               enabled: bool | None = None) -> dict[str, object]:
    """Paged rules; exact event/channel/enabled filters, allow-list sort."""
    clauses: list[str] = []
    params: list[object] = []
    if event is not None:
        clauses.append("event = ?")
        params.append(require_choice(event, "event", EVENTS))
    if channel is not None:
        clauses.append("channel = ?")
        params.append(require_choice(channel, "channel", CHANNELS))
    if enabled is not None:
        if not isinstance(enabled, bool):
            raise ValidationError("enabled must be a boolean", detail=repr(enabled))
        clauses.append("enabled = ?")
        params.append(int(enabled))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = paged(store, select="SELECT *", from_where=f"notification_rules{where}",
                 params=tuple(params), order="id", page=page, sort=sort, sorts=_SORTS)
    count = total(store, f"notification_rules{where}", tuple(params))
    return page_of([rule_view(row) for row in rows], count, page)


def set_rule_enabled(store: Store, *, actor: str, code: str, enabled: bool,
                     at: str | None = None) -> dict[str, object]:
    """Enable/disable one rule; queued messages suppress at send time."""
    who, clean, moment = require_actor(actor), rule_code(code), stamp(at)
    if not isinstance(enabled, bool):
        raise ValidationError("enabled must be a boolean", detail=repr(enabled))
    with store.transaction() as conn:
        row = fetch(conn, "rule", clean)
        if bool(int(str(row["enabled"]))) == enabled:
            raise ConflictError(f"rule already {'enabled' if enabled else 'disabled'}",
                                detail=clean)
        conn.execute(
            "UPDATE notification_rules SET enabled = ?, updated_at = ?, updated_by = ?"
            " WHERE code = ?", (int(enabled), moment, who, clean))
        audit(conn, who, "notify.rule.enable" if enabled else "notify.rule.disable",
              clean, {"enabled": enabled}, moment)
        updated = fetch(conn, "rule", clean)
    return rule_view(updated)
