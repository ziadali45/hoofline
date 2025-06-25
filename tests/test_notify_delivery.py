"""Delivery: log sends, no fake-sent, suppression, retries."""
from __future__ import annotations

from tests.notify_fixtures import STAMP, make_rule, queue_one

from hoofline import notifications
from hoofline.records import Page
from hoofline.store import Store


def _deliveries(store: Store, ref: str) -> list[dict[str, object]]:
    page = notifications.list_deliveries(store, page=Page(limit=100), ref=ref)
    items = page["items"]
    assert isinstance(items, list)
    return items


def test_log_channel_sends_and_records(yard_store: Store) -> None:
    make_rule(yard_store)
    queued = queue_one(yard_store)
    result = notifications.send_pending(yard_store, actor="jo", at=STAMP)
    assert (result["attempted"], result["sent"], result["no_transport"]) == (1, 1, 0)
    sent = notifications.get_notification(yard_store, str(queued["ref"]))
    assert sent["status"] == "sent" and sent["sent_at"] == STAMP
    assert sent["attempt_count"] == 1 and sent["last_detail"] == "written to yard log"
    rows = _deliveries(yard_store, str(queued["ref"]))
    assert [row["result"] for row in rows] == ["sent"]
    assert notifications.send_pending(yard_store, actor="jo", at=STAMP)["attempted"] == 0


def test_email_without_transport_never_fake_sent(yard_store: Store) -> None:
    make_rule(yard_store, channel="email")
    queued = queue_one(yard_store, recipient="sam@example.com")
    result = notifications.send_pending(yard_store, actor="jo", at=STAMP)
    assert (result["sent"], result["no_transport"]) == (0, 1)
    still = notifications.get_notification(yard_store, str(queued["ref"]))
    assert still["status"] == "queued" and still["sent_at"] is None
    assert still["attempt_count"] == 0
    assert "no transport configured for email" in str(still["last_detail"])
    rows = _deliveries(yard_store, str(queued["ref"]))
    assert [row["result"] for row in rows] == ["no_transport"]


def test_disabled_rule_suppresses_at_send(yard_store: Store) -> None:
    make_rule(yard_store)
    queued = queue_one(yard_store)
    notifications.set_rule_enabled(yard_store, actor="jo", code="INV-DUE", enabled=False)
    result = notifications.send_pending(yard_store, actor="jo", at=STAMP)
    assert result["suppressed"] == 1 and result["sent"] == 0
    suppressed = notifications.get_notification(yard_store, str(queued["ref"]))
    assert suppressed["status"] == "suppressed"
    assert "disabled before send" in str(suppressed["last_detail"])
