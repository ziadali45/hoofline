"""Notification metrics and health invariants."""

from __future__ import annotations

from pathlib import Path

from tests.notify_fixtures import STAMP, make_rule, queue_one

from hoofline import notifications
from hoofline.store import Store


def test_metrics_counts(yard_store: Store) -> None:
    make_rule(yard_store)
    make_rule(yard_store, "MAIL", channel="email", enabled=False)
    queue_one(yard_store, entity_id="INV-1")
    queue_one(yard_store, entity_id="INV-2")
    notifications.send_pending(yard_store, actor="jo", at=STAMP, limit=1)
    notifications.set_schedule(yard_store, actor="jo", code="DAILY", cron="0 7 * * *")
    notifications.generate_digest(yard_store, actor="jo", period="2027-01", at=STAMP)
    metrics = notifications.notification_metrics(yard_store)
    assert (metrics["rules_total"], metrics["rules_enabled"]) == (2, 1)
    assert metrics["by_status"] == {"queued": 1, "sent": 1}
    assert metrics["by_channel"] == {"log": 2}
    assert metrics["deliveries_by_result"] == {"sent": 1}
    assert (metrics["schedules_total"], metrics["digests_total"]) == (1, 1)
    assert metrics["broken_invariants"] == 0
    health = notifications.notification_health(yard_store)
    assert health["status"] == "ok" and "1 queued" in str(health["detail"])


def test_health_warns_on_dead_and_errors_on_broken(yard_store: Store) -> None:
    make_rule(yard_store)
    queued = queue_one(yard_store)
    with yard_store.transaction() as conn:
        conn.execute(
            "UPDATE notifications SET status = 'dead', attempt_count = 4 WHERE ref = ?",
            (queued["ref"],),
        )
    assert notifications.notification_health(yard_store)["status"] == "warn"
    with yard_store.transaction() as conn:
        conn.execute(
            "UPDATE notifications SET status = 'failed', attempt_count = 1,"
            " next_attempt_at = NULL WHERE ref = ?",
            (queued["ref"],),
        )
    health = notifications.notification_health(yard_store)
    assert health["status"] == "error" and "invariant" in str(health["detail"])
    assert notifications.notification_metrics(yard_store)["broken_invariants"] == 1


def test_health_missing_tables(tmp_path: Path) -> None:
    with Store(tmp_path / "empty.db") as store:
        assert notifications.notification_tables_present(store) is False
        health = notifications.notification_health(store)
        assert health["status"] == "error" and "run init" in str(health["detail"])
