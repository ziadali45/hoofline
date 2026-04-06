"""Sweep generation: lead windows, idempotence, recipients."""

from __future__ import annotations

import pytest
from tests.notify_fixtures import (
    TODAY,
    listed_notifications,
    make_rule,
    owned_horse,
    owner_with_email,
    seed_contract,
    seed_invoice,
    seed_lesson,
    seed_passport,
    seed_programme,
    seed_stock,
    seed_tack,
    seed_visit,
)

from hoofline import notifications
from hoofline.errors import ConflictError
from hoofline.store import Store

_listed = listed_notifications


def test_invoice_due_lead_boundary_and_idempotence(yard_store: Store) -> None:
    owner_id = int(str(owner_with_email(yard_store)["id"]))
    for ref, due in (("INV-EDGE01", "2027-01-08"), ("INV-LATE01", "2027-01-09")):
        seed_invoice(yard_store, owner_id, ref=ref, due_on=due)
    seed_invoice(
        yard_store, owner_id, ref="INV-PAID01", due_on="2027-01-06", status="paid", paid_cents=12000
    )
    make_rule(yard_store, channel="email", lead_days=3)
    first = notifications.sweep(yard_store, actor="jo", today=TODAY)
    assert (first["created"], first["skipped"]) == (1, 0)
    listed = _listed(yard_store)
    assert ([item["entity_id"] for item in listed], listed[0]["recipient"]) == (
        ["INV-EDGE01"],
        "sam@example.com",
    )
    assert "12000 USD cents" in str(listed[0]["body"])
    second = notifications.sweep(yard_store, actor="jo", today=TODAY)
    assert (second["created"], second["skipped"], len(_listed(yard_store))) == (0, 1, 1)


def test_invoice_overdue_balance_and_sms_recipient(yard_store: Store) -> None:
    owner_id = int(str(owner_with_email(yard_store)["id"]))
    seed_invoice(
        yard_store,
        owner_id,
        ref="INV-OVER01",
        due_on="2027-01-01",
        status="part_paid",
        paid_cents=2000,
        credited_cents=1000,
    )
    seed_invoice(yard_store, owner_id, ref="INV-DUE001", due_on=TODAY)
    make_rule(yard_store, "INV-OVER", event="invoice_overdue", channel="sms", lead_days=0)
    assert notifications.sweep(yard_store, actor="jo", today=TODAY)["created"] == 1
    listed = _listed(yard_store)
    assert (listed[0]["entity_id"], listed[0]["recipient"]) == ("INV-OVER01", "+447700900123")
    assert "9000 USD cents" in str(listed[0]["body"])


def test_programme_visit_lesson_sources(yard_store: Store) -> None:
    owner = owner_with_email(yard_store)
    horse = owned_horse(yard_store, owner)
    horse_id, owner_id = int(str(horse["id"])), int(str(owner["id"]))
    seed_programme(yard_store, horse_id, next_due_on="2027-01-08")
    seed_programme(yard_store, horse_id, kind="worming", next_due_on="2027-01-20")
    seed_visit(yard_store, horse_id)
    seed_lesson(yard_store, owner_id)
    make_rule(yard_store, "VACC", event="vaccination_due", channel="email", lead_days=3)
    make_rule(yard_store, "WORM", event="worming_due", lead_days=3)
    make_rule(yard_store, "VISIT", event="visit_tomorrow", lead_days=1)
    make_rule(yard_store, "LESSON", event="lesson_tomorrow", channel="email", lead_days=1)
    result = notifications.sweep(yard_store, actor="jo", today=TODAY)
    assert result["created"] == 3
    listed = _listed(yard_store)
    assert [item["event"] for item in listed] == [
        "lesson_tomorrow",
        "visit_tomorrow",
        "vaccination_due",
    ]
    assert {item["recipient"] for item in listed} == {"sam@example.com", str(owner["ref"])}


def test_sweep_disabled_rule_and_schedule_stamp(yard_store: Store) -> None:
    seed_invoice(yard_store, int(str(owner_with_email(yard_store)["id"])))
    make_rule(yard_store, enabled=False)
    notifications.set_schedule(yard_store, actor="jo", code="DAILY", cron="0 7 * * *")
    result = notifications.sweep(
        yard_store, actor="jo", today=TODAY, schedule="DAILY", at="2027-01-05T07:00:00Z"
    )
    assert (result["created"], result["rules"]) == (0, [])
    assert notifications.get_schedule(yard_store, "DAILY")["last_run_at"] == "2027-01-05T07:00:00Z"
    notifications.set_schedule_enabled(yard_store, actor="jo", code="DAILY", enabled=False)
    with pytest.raises(ConflictError, match="disabled"):
        notifications.sweep(yard_store, actor="jo", today=TODAY, schedule="DAILY")


def test_passport_stock_contract_sources(yard_store: Store) -> None:
    owner = owner_with_email(yard_store)
    horse = owned_horse(yard_store, owner)
    seed_passport(yard_store, int(str(horse["id"])), expires_on="2027-01-20")
    seed_stock(yard_store, on_hand_x100=1000, reorder_x100=1000)
    seed_contract(yard_store, int(str(horse["id"])), int(str(owner["id"])))
    make_rule(yard_store, "PASS", event="passport_expiry", lead_days=30)
    make_rule(yard_store, "STOCK", event="stock_reorder", lead_days=0)
    make_rule(yard_store, "NOTICE", event="contract_notice_end", lead_days=7)
    result = notifications.sweep(yard_store, actor="jo", today=TODAY)
    assert result["created"] == 3
    listed = _listed(yard_store)
    assert [item["entity_type"] for item in listed] == ["stock_item", "contract", "passport"]
    stock = listed[0]
    assert stock["recipient"] == "yard" and "1000 x100" in str(stock["body"])
    again = notifications.sweep(yard_store, actor="jo", today=TODAY)
    assert (again["created"], again["skipped"]) == (0, 3)
    tomorrow = notifications.sweep(yard_store, actor="jo", today="2027-01-06")
    assert tomorrow["created"] == 1  # stock reorder reminds daily


def test_tack_sources_empty_then_seeded(yard_store: Store) -> None:
    make_rule(yard_store, "FIT", event="tack_fit_due", lead_days=7)
    make_rule(yard_store, "LOAN", event="loan_overdue", lead_days=0)
    assert notifications.sweep(yard_store, actor="jo", today=TODAY)["created"] == 0
    seed_tack(yard_store)
    result = notifications.sweep(yard_store, actor="jo", today=TODAY)
    assert result["created"] == 2
    listed = _listed(yard_store)
    assert [item["entity_type"] for item in listed] == ["tack_loan", "tack_item"]
    assert listed[0]["recipient"] == "Ana Ruiz"
