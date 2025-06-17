"""Manual queueing: dedupe keys, disabled rules, listing."""
from __future__ import annotations

import pytest
from tests.notify_fixtures import make_rule, queue_one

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


@pytest.mark.parametrize("over", [
    {"dedupe": "no-pipes"}, {"dedupe": "a|b|c"}, {"due_at": "08/01/2027"},
    {"due_at": "2027-01-08T10:00:00"}, {"recipient": " "}, {"subject": ""},
    {"entity_id": "has|pipe"},
])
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
