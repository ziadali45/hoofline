"""Notifications & reminders: public facade over the notify modules.

Implementation lives in :mod:`hoofline.notify_rules`,
:mod:`hoofline.notify_schedules`, :mod:`hoofline.notify_queue`,
:mod:`hoofline.notify_sources`, :mod:`hoofline.notify_sweep`,
:mod:`hoofline.notify_delivery`, :mod:`hoofline.notify_digest`, and
:mod:`hoofline.notify_report`; see ``docs/notifications.md``.
"""

from __future__ import annotations

from hoofline.notify_common import (
    CHANNELS,
    DELIVERY_RESULTS,
    EVENTS,
    MAX_ATTEMPTS,
    MAX_LEAD_DAYS,
    RETRY_HOURS,
    STATUSES,
    TRANSITIONS,
    cron_like,
    dedupe_key,
)
from hoofline.notify_delivery import (
    list_deliveries,
    retry_notification,
    send_pending,
    suppress_notification,
)
from hoofline.notify_digest import generate_digest, get_digest, list_digests, period_bounds
from hoofline.notify_queue import get_notification, list_notifications, queue_notification
from hoofline.notify_report import (
    notification_health,
    notification_metrics,
    notification_tables_present,
)
from hoofline.notify_rules import get_rule, list_rules, set_rule, set_rule_enabled
from hoofline.notify_schedules import (
    get_schedule,
    list_schedules,
    set_schedule,
    set_schedule_enabled,
)
from hoofline.notify_sweep import sweep

__all__ = [
    "CHANNELS",
    "DELIVERY_RESULTS",
    "EVENTS",
    "MAX_ATTEMPTS",
    "MAX_LEAD_DAYS",
    "RETRY_HOURS",
    "STATUSES",
    "TRANSITIONS",
    "cron_like",
    "dedupe_key",
    "generate_digest",
    "get_digest",
    "get_notification",
    "get_rule",
    "get_schedule",
    "list_deliveries",
    "list_digests",
    "list_notifications",
    "list_rules",
    "list_schedules",
    "notification_health",
    "notification_metrics",
    "notification_tables_present",
    "period_bounds",
    "queue_notification",
    "retry_notification",
    "send_pending",
    "set_rule",
    "set_rule_enabled",
    "set_schedule",
    "set_schedule_enabled",
    "suppress_notification",
    "sweep",
]
