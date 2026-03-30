"""Manual queueing: dedupe keys, disabled rules, listing."""

from __future__ import annotations

import pytest
from tests.notify_fixtures import make_rule, page_values, queue_one

from hoofline import notifications
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_queue_snapshots_rule_and_dedupe_key(yard_store: Store) -> None:
    make_rule(yard_store, channel="email")
    queued = queue_one(yard_store)
    assert str(queued["ref"]).startswith("NTF-")
    assert queued["status"] == "queued" and queued["channel"] == "email"
    assert queued["event"] == "invoice_due" and queued["attempt_count"] == 0
    assert queued["dedupe_key"] == "INV-DUE|invoice|INV-TEST01|2027-01-08"
    make_rule(yard_store, channel="sms")  # rule edit does not rewrite queued
    assert notifications.get_notification(yard_store, str(queued["ref"]))["channel"] == "email"


def test_queue_dedupe_collision_conflicts(yard_store: Store) -> None:
    make_rule(yard_store)
    first = queue_one(yard_store)
    with pytest.raises(ConflictError, match="already queued") as caught:
        queue_one(yard_store, subject="again")
    assert str(first["ref"]) in str(caught.value.detail)
    other = queue_one(yard_store, dedupe="INV-DUE|invoice|INV-TEST01|2027-01-09")
    assert other["ref"] != first["ref"]


@pytest.mark.parametrize(
    "over",
    [
        {"dedupe": "no-pipes"},
        {"dedupe": "a|b|c"},
        {"due_at": "08/01/2027"},
        {"due_at": "2027-01-08T10:00:00"},
        {"recipient": " "},
        {"subject": ""},
        {"entity_id": "has|pipe"},
    ],
)
def test_queue_validation(yard_store: Store, over: dict[str, object]) -> None:
    make_rule(yard_store)
    with pytest.raises(ValidationError):
        queue_one(yard_store, **over)


def test_queue_disabled_or_missing_rule(yard_store: Store) -> None:
    make_rule(yard_store, enabled=False)
    with pytest.raises(ConflictError, match="disabled"):
        queue_one(yard_store)
    with pytest.raises(NotFoundError):
        queue_one(yard_store, rule="NOPE-1")
    with pytest.raises(NotFoundError):
        notifications.get_notification(yard_store, "NTF-NOPE01")


def test_list_notifications_filters_and_sort(yard_store: Store) -> None:
    make_rule(yard_store)
    make_rule(yard_store, "VACC", event="vaccination_due", channel="sms")
    first = queue_one(yard_store, due_at="2027-01-09")
    second = queue_one(
        yard_store, rule="VACC", entity_type="horse", entity_id="HRS-1", due_at="2027-01-07"
    )
    page = notifications.list_notifications(yard_store, page=Page(), sort="due_at")
    assert page_values(page, "ref") == [second["ref"], first["ref"]]
    by_rule = notifications.list_notifications(yard_store, page=Page(), rule="vacc")
    assert page_values(by_rule, "ref") == [second["ref"]]
    by_channel = notifications.list_notifications(yard_store, page=Page(), channel="sms")
    assert page_values(by_channel, "event") == ["vaccination_due"]
    queued = notifications.list_notifications(
        yard_store, page=Page(), status="queued", entity_type="invoice"
    )
    assert page_values(queued, "ref") == [first["ref"]]
    with pytest.raises(ValidationError):
        notifications.list_notifications(yard_store, page=Page(), status="bogus")
    with pytest.raises(ValidationError):
        notifications.list_notifications(yard_store, page=Page(), sort="body")
