"""Delivery: log sends, no fake-sent, suppression, retries."""
from __future__ import annotations

import pytest
from tests.notify_fixtures import STAMP, make_rule, queue_one

from hoofline import notifications
from hoofline.errors import ConflictError, ValidationError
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


def _boom(_view: dict[str, object]) -> str:
    raise RuntimeError("smtp down")


def test_retry_schedule_then_dead(yard_store: Store) -> None:
    make_rule(yard_store, channel="email")
    queued = queue_one(yard_store, recipient="sam@example.com")
    ref = str(queued["ref"])
    first = notifications.send_pending(yard_store, actor="jo", at=STAMP, transport=_boom)
    assert first["failed"] == 1
    failed = notifications.get_notification(yard_store, ref)
    assert (failed["status"], failed["attempt_count"]) == ("failed", 1)
    assert failed["next_attempt_at"] == "2027-01-01T10:00:00Z"  # +1h
    early = notifications.send_pending(yard_store, actor="jo", at="2027-01-01T09:30:00Z",
                                       transport=_boom)
    assert early["attempted"] == 0 and early["requeued"] == 0
    second = notifications.send_pending(yard_store, actor="jo", at="2027-01-01T10:00:00Z",
                                        transport=_boom)
    assert (second["requeued"], second["failed"]) == (1, 1)
    assert notifications.get_notification(yard_store, ref)["next_attempt_at"] == \
        "2027-01-01T16:00:00Z"  # +6h
    notifications.send_pending(yard_store, actor="jo", at="2027-01-01T16:00:00Z",
                               transport=_boom)
    assert notifications.get_notification(yard_store, ref)["next_attempt_at"] == \
        "2027-01-02T16:00:00Z"  # +24h
    fourth = notifications.send_pending(yard_store, actor="jo", at="2027-01-02T16:00:00Z",
                                        transport=_boom)
    assert fourth["dead"] == 1
    dead = notifications.get_notification(yard_store, ref)
    assert (dead["status"], dead["attempt_count"], dead["next_attempt_at"]) == ("dead", 4, None)
    assert [row["result"] for row in _deliveries(yard_store, ref)] == ["failed"] * 4
    revived = notifications.retry_notification(yard_store, actor="jo", ref=ref, at=STAMP)
    assert (revived["status"], revived["attempt_count"]) == ("queued", 0)
    sent = notifications.send_pending(yard_store, actor="jo", at=STAMP,
                                      transport=lambda _view: "smtp accepted")
    assert sent["sent"] == 1
    assert notifications.get_notification(yard_store, ref)["last_detail"] == "smtp accepted"


def test_manual_suppress_and_terminal_conflicts(yard_store: Store) -> None:
    make_rule(yard_store)
    queued = queue_one(yard_store)
    ref = str(queued["ref"])
    suppressed = notifications.suppress_notification(
        yard_store, actor="jo", ref=ref, reason="owner asked", at=STAMP)
    assert suppressed["status"] == "suppressed"
    assert [row["result"] for row in _deliveries(yard_store, ref)] == ["suppressed"]
    with pytest.raises(ConflictError, match="suppressed to queued"):
        notifications.retry_notification(yard_store, actor="jo", ref=ref)
    with pytest.raises(ConflictError, match="suppressed to suppressed"):
        notifications.suppress_notification(yard_store, actor="jo", ref=ref, reason="again")
    with pytest.raises(ValidationError):
        notifications.suppress_notification(yard_store, actor="jo", ref=ref, reason=" ")


def test_send_pending_limit_bounds(yard_store: Store) -> None:
    make_rule(yard_store)
    queue_one(yard_store, entity_id="INV-1")
    queue_one(yard_store, entity_id="INV-2")
    for bad in (0, 501, True):
        with pytest.raises(ValidationError):
            notifications.send_pending(yard_store, actor="jo", at=STAMP, limit=bad)  # type: ignore[arg-type]
    result = notifications.send_pending(yard_store, actor="jo", at=STAMP, limit=1)
    assert (result["attempted"], result["sent"]) == (1, 1)


def test_list_deliveries_result_filter(yard_store: Store) -> None:
    make_rule(yard_store)
    make_rule(yard_store, "MAIL", channel="email")
    queue_one(yard_store, entity_id="INV-1")
    queue_one(yard_store, rule="MAIL", entity_id="INV-2", recipient="sam@example.com")
    notifications.send_pending(yard_store, actor="jo", at=STAMP)
    sent = notifications.list_deliveries(yard_store, page=Page(), result="sent")
    assert sent["total"] == 1
    held = notifications.list_deliveries(yard_store, page=Page(), result="no_transport")
    assert held["total"] == 1
    with pytest.raises(ValidationError):
        notifications.list_deliveries(yard_store, page=Page(), result="bogus")
