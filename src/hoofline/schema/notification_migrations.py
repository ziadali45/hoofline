"""Notifications & reminders migrations 75-79 (group 14).

Rules decide what the sweep looks for; notifications are the queued
messages (``NTF-`` refs) with a unique ``dedupe_key`` of
``rule|entity|due_date`` so re-running a sweep creates zero
duplicates. Channel and event snapshot onto each notification:
editing a rule never rewrites a message already queued. Deliveries
record every attempt honestly -- a channel with no configured
transport stays ``queued`` with an explicit reason, never fake-sent.
Schedules name the sweeps an operator runs; digests snapshot their
period totals at generation. Money in a body is integer USD cents.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table

_EVENTS = (
    "'invoice_due', 'invoice_overdue', 'vaccination_due', 'worming_due', "
    "'visit_tomorrow', 'lesson_tomorrow', 'passport_expiry', "
    "'stock_reorder', 'tack_fit_due', 'loan_overdue', 'contract_notice_end'"
)
_CHANNELS = "'log', 'email', 'sms', 'webhook'"
_STATUSES = "'queued', 'sent', 'failed', 'dead', 'suppressed'"

NOTIFICATION_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        75,
        "notification_rules",
        _table(
            "notification_rules",
            "id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, "
            f"event TEXT NOT NULL CHECK (event IN ({_EVENTS})), "
            f"channel TEXT NOT NULL CHECK (channel IN ({_CHANNELS})), "
            "lead_days INTEGER NOT NULL CHECK (lead_days BETWEEN 0 AND 365), "
            "enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)), "
            "description TEXT, " + _META,
            "CREATE INDEX idx_notify_rules_event ON notification_rules "
            "(event, enabled, code)",
        ),
    ),
)
