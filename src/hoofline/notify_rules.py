"""Notification rules (migration 75): what the sweep looks for.

A rule binds one event to one channel with a lead time in days.
``set_rule`` upserts by code in one ``BEGIN IMMEDIATE`` transaction;
disabling a rule stops new generation and suppresses its still-queued
notifications at send time, but never deletes history. Editing a rule
does not rewrite notifications already queued -- they snapshot the
event and channel they were created with.
"""

from __future__ import annotations

from hoofline.errors import ValidationError
from hoofline.notify_common import (
    CHANNELS, EVENTS, MAX_LEAD_DAYS, audit, fetch, rule_code, rule_view, stamp,
)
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
