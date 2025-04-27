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
    Migration(
        76,
        "notifications",
        _table(
            "notifications",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "rule_code TEXT NOT NULL REFERENCES notification_rules (code), "
            f"event TEXT NOT NULL CHECK (event IN ({_EVENTS})), "
            f"channel TEXT NOT NULL CHECK (channel IN ({_CHANNELS})), "
            "entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, "
            "recipient TEXT NOT NULL, subject TEXT NOT NULL, "
            "body TEXT NOT NULL, due_at TEXT NOT NULL, "
            f"status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ({_STATUSES})), "
            "dedupe_key TEXT NOT NULL UNIQUE, "
            "attempt_count INTEGER NOT NULL DEFAULT 0 "
            "CHECK (attempt_count BETWEEN 0 AND 99), "
            "next_attempt_at TEXT, last_detail TEXT, sent_at TEXT, " + _META,
            "CREATE INDEX idx_notifications_status ON notifications "
            "(status, next_attempt_at, due_at)",
            "CREATE INDEX idx_notifications_entity ON notifications "
            "(entity_type, entity_id, due_at)",
            "CREATE INDEX idx_notifications_rule ON notifications (rule_code, status)",
        ),
    ),
    Migration(
        77,
        "notification_deliveries",
        _table(
            "notification_deliveries",
            "id INTEGER PRIMARY KEY, "
            "notification_id INTEGER NOT NULL REFERENCES notifications (id), "
            "attempted_at TEXT NOT NULL, actor TEXT NOT NULL, "
            "result TEXT NOT NULL CHECK (result IN "
            "('sent', 'failed', 'suppressed', 'no_transport')), "
            "detail TEXT NOT NULL, " + _META,
            "CREATE INDEX idx_deliveries_notification ON "
            "notification_deliveries (notification_id, attempted_at)",
            "CREATE INDEX idx_deliveries_result ON "
            "notification_deliveries (result, attempted_at)",
        ),
    ),
    Migration(
        78,
        "reminder_schedules",
        _table(
            "reminder_schedules",
            "id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, "
            "cron_like TEXT NOT NULL, last_run_at TEXT, "
            "enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)), "
            "description TEXT, " + _META,
            "CREATE INDEX idx_schedules_enabled ON reminder_schedules (enabled, code)",
        ),
    ),
    Migration(
        79,
        "digests",
        _table(
            "digests",
            "id INTEGER PRIMARY KEY, period TEXT NOT NULL UNIQUE, "
            "period_start TEXT NOT NULL, period_end TEXT NOT NULL, "
            "generated_at TEXT NOT NULL, generated_by TEXT NOT NULL, "
            "total_count INTEGER NOT NULL CHECK (total_count >= 0), "
            "queued_count INTEGER NOT NULL CHECK (queued_count >= 0), "
            "sent_count INTEGER NOT NULL CHECK (sent_count >= 0), "
            "failed_count INTEGER NOT NULL CHECK (failed_count >= 0), "
            "dead_count INTEGER NOT NULL CHECK (dead_count >= 0), "
            "suppressed_count INTEGER NOT NULL CHECK (suppressed_count >= 0), "
            "body TEXT NOT NULL, " + _META
            + ", CHECK (period_end >= period_start), "
            "CHECK (total_count = queued_count + sent_count + failed_count "
            "+ dead_count + suppressed_count)",
            "CREATE INDEX idx_digests_period ON digests (period_start, period_end)",
        ),
    ),
)
