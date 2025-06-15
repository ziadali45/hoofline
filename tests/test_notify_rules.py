"""Notification rules and schedules: CRUD, validation, listing."""
from __future__ import annotations

import pytest
from tests.notify_fixtures import make_rule

from hoofline import notifications
from hoofline.errors import ConflictError, NotFoundError, ValidationError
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


def test_rule_toggle_conflicts_and_missing(yard_store: Store) -> None:
    make_rule(yard_store)
    off = notifications.set_rule_enabled(yard_store, actor="jo", code="INV-DUE",
                                         enabled=False)
    assert off["enabled"] is False
    with pytest.raises(ConflictError, match="already disabled"):
        notifications.set_rule_enabled(yard_store, actor="jo", code="INV-DUE", enabled=False)
    with pytest.raises(NotFoundError):
        notifications.set_rule_enabled(yard_store, actor="jo", code="NOPE-1", enabled=True)
    with pytest.raises(NotFoundError):
        notifications.get_rule(yard_store, "NOPE-1")


def test_schedule_crud_and_cron_validation(yard_store: Store) -> None:
    created = notifications.set_schedule(yard_store, actor="jo", code="DAILY",
                                         cron="0 7 * * *", description="morning sweep")
    assert created["cron_like"] == "0 7 * * *" and created["last_run_at"] is None
    updated = notifications.set_schedule(yard_store, actor="jo", code="DAILY",
                                         cron="*/15 7-19 * * 1-5", enabled=False)
    assert updated["enabled"] is False and updated["id"] == created["id"]
    assert notifications.get_schedule(yard_store, "daily")["cron_like"].startswith("*/15")
    assert _codes(notifications.list_schedules(yard_store, page=Page(),
                                               enabled=False)) == ["DAILY"]
    on = notifications.set_schedule_enabled(yard_store, actor="jo", code="DAILY",
                                            enabled=True)
    assert on["enabled"] is True
    with pytest.raises(ConflictError, match="already enabled"):
        notifications.set_schedule_enabled(yard_store, actor="jo", code="DAILY", enabled=True)


@pytest.mark.parametrize("cron", ["0 7 * *", "60 7 * * *", "0 24 * * *", "0 7 0 * *",
                                  "0 7 * 13 *", "0 7 * * 8", "*/0 7 * * *", "a b c d e",
                                  "0 7 * * 5-1", ""])
def test_cron_like_rejected(yard_store: Store, cron: str) -> None:
    with pytest.raises(ValidationError):
        notifications.set_schedule(yard_store, actor="jo", code="BAD", cron=cron)


@pytest.mark.parametrize("cron", ["0 7 * * *", "*/15 * * * *", "0,30 7-19 1,15 1-12 0-7"])
def test_cron_like_accepted(cron: str) -> None:
    assert notifications.cron_like(cron) == cron
