"""Notification rules and schedules: CRUD, validation, listing."""
from __future__ import annotations

import pytest
from tests.notify_fixtures import make_rule

from hoofline import notifications
from hoofline.errors import ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_rule_create_update_and_show(yard_store: Store) -> None:
    created = make_rule(yard_store, description="warn owners")
    assert (created["code"], created["enabled"], created["lead_days"]) == ("INV-DUE", True, 3)
    updated = make_rule(yard_store, channel="email", lead_days=7, enabled=False)
    assert updated["id"] == created["id"] and updated["channel"] == "email"
    assert (updated["lead_days"], updated["enabled"]) == (7, False)
    assert notifications.get_rule(yard_store, "inv-due")["channel"] == "email"
    actions = [r["action"] for r in yard_store.query(
        "SELECT action FROM audit_log WHERE entity_type='notification' ORDER BY id")]
    assert actions == ["notify.rule.create", "notify.rule.update"]


@pytest.mark.parametrize("over", [{"event": "bogus"}, {"channel": "pigeon"}, {"lead_days": -1},
                                  {"lead_days": 366}, {"lead_days": True}, {"enabled": 1}])
def test_rule_validation_is_loud(yard_store: Store, over: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_rule(yard_store, **over)


def test_rule_code_normalized_and_validated(yard_store: Store) -> None:
    assert make_rule(yard_store, "inv_due-2")["code"] == "INV_DUE-2"
    for bad in ("x", "has space", "dot.name", ""):
        with pytest.raises(ValidationError):
            make_rule(yard_store, bad)


def _codes(page: dict[str, object]) -> list[object]:
    items = page["items"]
    assert isinstance(items, list)
    return [item["code"] for item in items]


def test_rule_list_filters_sort_and_page(yard_store: Store) -> None:
    make_rule(yard_store, "A-DUE")
    make_rule(yard_store, "B-OVER", event="invoice_overdue", channel="email", lead_days=0)
    make_rule(yard_store, "C-OFF", enabled=False)
    page = notifications.list_rules(yard_store, page=Page(limit=2), sort="-lead_days")
    assert (page["total"], page["has_more"], _codes(page)) == (3, True, ["A-DUE", "C-OFF"])
    assert _codes(notifications.list_rules(yard_store, page=Page(), event="invoice_overdue")) \
        == ["B-OVER"]
    assert _codes(notifications.list_rules(yard_store, page=Page(), enabled=False)) == ["C-OFF"]
    with pytest.raises(ValidationError):
        notifications.list_rules(yard_store, page=Page(), sort="bogus")
