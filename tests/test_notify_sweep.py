"""Sweep generation: lead windows, idempotence, recipients."""
from __future__ import annotations

from tests.notify_fixtures import TODAY, make_rule, owner_with_email, seed_invoice

from hoofline import notifications
from hoofline.records import Page
from hoofline.store import Store


def _listed(store: Store) -> list[dict[str, object]]:
    items = notifications.list_notifications(store, page=Page(limit=100), sort="due_at")["items"]
    assert isinstance(items, list)
    return items


def test_invoice_due_lead_boundary_and_idempotence(yard_store: Store) -> None:
    owner_id = int(str(owner_with_email(yard_store)["id"]))
    for ref, due in (("INV-EDGE01", "2027-01-08"), ("INV-LATE01", "2027-01-09")):
        seed_invoice(yard_store, owner_id, ref=ref, due_on=due)
    seed_invoice(yard_store, owner_id, ref="INV-PAID01", due_on="2027-01-06", status="paid",
                 paid_cents=12000)
    make_rule(yard_store, channel="email", lead_days=3)
    first = notifications.sweep(yard_store, actor="jo", today=TODAY)
    assert (first["created"], first["skipped"]) == (1, 0)
    listed = _listed(yard_store)
    assert ([item["entity_id"] for item in listed], listed[0]["recipient"]) == \
        (["INV-EDGE01"], "sam@example.com")
    assert "12000 USD cents" in str(listed[0]["body"])
    second = notifications.sweep(yard_store, actor="jo", today=TODAY)
    assert (second["created"], second["skipped"], len(_listed(yard_store))) == (0, 1, 1)


def test_invoice_overdue_balance_and_sms_recipient(yard_store: Store) -> None:
    owner_id = int(str(owner_with_email(yard_store)["id"]))
    seed_invoice(yard_store, owner_id, ref="INV-OVER01", due_on="2027-01-01", status="part_paid",
                 paid_cents=2000, credited_cents=1000)
    seed_invoice(yard_store, owner_id, ref="INV-DUE001", due_on=TODAY)
    make_rule(yard_store, "INV-OVER", event="invoice_overdue", channel="sms", lead_days=0)
    assert notifications.sweep(yard_store, actor="jo", today=TODAY)["created"] == 1
    listed = _listed(yard_store)
    assert (listed[0]["entity_id"], listed[0]["recipient"]) == ("INV-OVER01", "+447700900123")
    assert "9000 USD cents" in str(listed[0]["body"])
