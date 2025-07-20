"""Notification metrics and health invariants.
Metrics feed the top-level health report. Invariants: a failed
notification below the attempt cap must carry a retry time, a dead
one must not, a sent one must carry ``sent_at``, and every
notification's rule must exist. Dead notifications are a warning
(operator action: manual retry), broken invariants are an error.
"""

from __future__ import annotations

from hoofline.notify_common import MAX_ATTEMPTS
from hoofline.records import scalar_int as scalar_sum
from hoofline.records import total
from hoofline.store import Store


def _group(store: Store, sql: str) -> dict[str, int]:
    return {str(row["name"]): int(str(row["n"])) for row in store.query(sql)}


def notification_metrics(store: Store) -> dict[str, object]:
    """Aggregate notification counters for health/metrics reporting."""
    return {
        "rules_total": total(store, "notification_rules"),
        "rules_enabled": total(store, "notification_rules WHERE enabled = 1"),
        "rules_by_event": _group(store, "SELECT event AS name, COUNT(*) AS n"
                                 " FROM notification_rules GROUP BY event"),
        "notifications_total": total(store, "notifications"),
        "by_status": _group(store, "SELECT status AS name, COUNT(*) AS n"
                            " FROM notifications GROUP BY status"),
        "by_channel": _group(store, "SELECT channel AS name, COUNT(*) AS n"
                             " FROM notifications GROUP BY channel"),
        "by_event": _group(store, "SELECT event AS name, COUNT(*) AS n"
                           " FROM notifications GROUP BY event"),
        "queued": total(store, "notifications WHERE status = 'queued'"),
        "dead": total(store, "notifications WHERE status = 'dead'"),
        "attempts_total": scalar_sum(
            store, "SELECT SUM(attempt_count) AS n FROM notifications"),
        "deliveries_total": total(store, "notification_deliveries"),
        "deliveries_by_result": _group(
            store, "SELECT result AS name, COUNT(*) AS n"
                   " FROM notification_deliveries GROUP BY result"),
        "schedules_total": total(store, "reminder_schedules"),
        "schedules_enabled": total(store, "reminder_schedules WHERE enabled = 1"),
        "digests_total": total(store, "digests"),
        "broken_invariants": scalar_sum(
            store,
            "SELECT COUNT(*) AS n FROM notifications WHERE"
            f" (status = 'failed' AND attempt_count < {MAX_ATTEMPTS}"
            "   AND next_attempt_at IS NULL)"
            " OR (status = 'dead' AND next_attempt_at IS NOT NULL)"
            " OR (status = 'sent' AND sent_at IS NULL)"
            " OR rule_code NOT IN (SELECT code FROM notification_rules)"),
    }


def notification_tables_present(store: Store) -> bool:
    row = store.query_one(
        "SELECT COUNT(*) AS n FROM sqlite_master"
        " WHERE type = 'table' AND name = 'notifications'")
    return bool(row and int(str(row["n"])))


def notification_health(store: Store) -> dict[str, object]:
    """Invariant status/detail for the top-level health report."""
    if not notification_tables_present(store):
        return {"status": "error", "detail": "notification tables not migrated; run init"}
    metrics = notification_metrics(store)
    broken = int(str(metrics["broken_invariants"]))
    if broken:
        return {"status": "error",
                "detail": f"{broken} notification invariant violations"}
    dead = int(str(metrics["dead"]))
    detail = (f"{metrics['rules_enabled']} rules enabled, {metrics['queued']} queued,"
              f" {metrics['notifications_total']} notifications, {dead} dead")
    return {"status": "warn" if dead else "ok", "detail": detail}
