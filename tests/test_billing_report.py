"""Statement, overdue sweep, late fees, metrics, settings, health."""

from __future__ import annotations

import pytest

from conftest import make_owner
from hoofline import billing
from hoofline.errors import NotFoundError, ValidationError
from hoofline.observability import check_billing, health_report
from hoofline.store import Store
from test_payments_credits import _issued, _pay


def test_statement_balance_equals_sum_of_parts(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    first = _issued(yard_store, owner_id, 10000)
    second = _issued(yard_store, owner_id, 5000)
    _pay(yard_store, str(first["ref"]), 4000)
    credit = billing.issue_credit(
        yard_store, actor="jo", owner_id=owner_id, amount_cents=3000,
        reason="goodwill", issued_on="2027-02-03",
    )
    billing.apply_credit(
        yard_store, actor="jo", credit_ref=str(credit["ref"]),
        invoice_ref=str(second["ref"]), amount_cents=1000, applied_on="2027-02-04",
    )
    draft = billing.create_invoice(
        yard_store, actor="jo", owner_id=owner_id,
        period_start="2027-03-01", period_end="2027-04-01",
        lines=[billing.LineInput("LIVERY", "March", 100, 99999)],
    )
    assert draft["status"] == "draft"  # shown, excluded from money owed
    statement = billing.statement(yard_store, owner_id=owner_id)
    assert statement["open_invoice_count"] == 2
    assert statement["invoiced_cents"] == 15000
    assert statement["paid_cents"] == 4000
    assert statement["credited_cents"] == 1000
    assert statement["balance_cents"] == 15000 - 4000 - 1000
    assert statement["credit_remaining_cents"] == 2000
    assert statement["net_balance_cents"] == 10000 - 2000
    invoices = statement["invoices"]
    assert isinstance(invoices, list) and len(invoices) == 3
    with pytest.raises(NotFoundError):
        billing.statement(yard_store, owner_id=999)


def test_overdue_sweep_idempotent(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    invoice = _issued(yard_store, owner_id)  # due 2027-02-15
    ref = str(invoice["ref"])
    early = billing.overdue_sweep(yard_store, actor="jo", as_of="2027-02-15")
    assert early["moved_to_overdue"] == []  # due date itself is not overdue
    swept = billing.overdue_sweep(yard_store, actor="jo", as_of="2027-02-16")
    assert swept["moved_to_overdue"] == [ref]
    assert swept["overdue_count"] == 1
    assert billing.get_invoice(yard_store, ref)["status"] == "overdue"
    again = billing.overdue_sweep(yard_store, actor="jo", as_of="2027-02-20")
    assert again["moved_to_overdue"] == [] and again["overdue_refs"] == [ref]
    _pay(yard_store, ref, 10000, received_on="2027-02-21")
    assert billing.get_invoice(yard_store, ref)["status"] == "paid"
    with pytest.raises(ValidationError):
        billing.overdue_sweep(yard_store, actor=" ", as_of="2027-02-21")


def test_late_fees_periods_cap_and_idempotence(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    invoice = _issued(yard_store, owner_id, 10000)  # due 2027-02-15
    ref = str(invoice["ref"])
    with pytest.raises(ValidationError, match="billing_late_fee_bp"):
        billing.generate_late_fees(yard_store, actor="jo", as_of="2027-03-20")
    # 33 days overdue = 2 started 30-day periods; 500 bp each on 10000
    result = billing.generate_late_fees(
        yard_store, actor="jo", as_of="2027-03-20", bp=500
    )
    created = result["created"]
    assert isinstance(created, list) and len(created) == 1
    fee_invoice = created[0]
    assert fee_invoice["kind"] == "late_fee" and fee_invoice["status"] == "draft"
    assert fee_invoice["total_cents"] == 1000
    assert fee_invoice["source_invoice_id"] == invoice["id"]
    lines = fee_invoice["lines"]
    assert isinstance(lines, list) and "2 started" in str(lines[0]["description"])
    assert billing.get_invoice(yard_store, ref)["total_cents"] == 10000  # untouched
    again = billing.generate_late_fees(
        yard_store, actor="jo", as_of="2027-03-20", bp=500
    )
    assert again["created"] == [] and again["skipped_refs"] == [ref]
    capped = billing.generate_late_fees(
        yard_store, actor="jo", as_of="2027-04-20", bp=500, cap_cents=700
    )
    capped_created = capped["created"]
    assert isinstance(capped_created, list) and len(capped_created) == 1
    assert capped_created[0]["total_cents"] == 700


def test_late_fee_terms_from_settings(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    _issued(yard_store, int(str(owner["id"])), 10000)
    billing.set_billing_setting(
        yard_store, actor="jo", key="billing_late_fee_bp", value=250
    )
    billing.set_billing_setting(
        yard_store, actor="jo", key="billing_late_fee_cap_cents", value=100
    )
    result = billing.generate_late_fees(yard_store, actor="jo", as_of="2027-02-20")
    created = result["created"]
    assert isinstance(created, list) and len(created) == 1
    assert created[0]["total_cents"] == 100  # 250 bp of 10000 = 250, capped
    assert result["bp"] == 250 and result["cap_cents"] == 100


def test_billing_settings_allow_list(yard_store: Store) -> None:
    assert billing.billing_settings(yard_store) == {
        "billing_late_fee_bp": None,
        "billing_late_fee_cap_cents": None,
        "billing_terms_days": None,
    }
    billing.set_billing_setting(
        yard_store, actor="jo", key="billing_terms_days", value=14
    )
    assert billing.billing_settings(yard_store)["billing_terms_days"] == 14
    with pytest.raises(ValidationError):
        billing.set_billing_setting(
            yard_store, actor="jo", key="yard_name", value=1
        )
    with pytest.raises(ValidationError):
        billing.set_billing_setting(
            yard_store, actor="jo", key="billing_terms_days", value=366
        )
    with pytest.raises(ValidationError):
        billing.set_billing_setting(
            yard_store, actor=" ", key="billing_terms_days", value=1
        )


def test_metrics_and_health(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    invoice = _issued(yard_store, owner_id, 10000)
    _pay(yard_store, str(invoice["ref"]), 2500)
    billing.set_price(
        yard_store, actor="jo", code="HAY", description="Hay",
        unit_cents=1200, tax_bp=0, effective_from="2027-01-01",
    )
    metrics = billing.billing_metrics(yard_store)
    assert metrics["outstanding_cents"] == 7500
    assert metrics["overdue_cents"] == 0
    assert metrics["active_price_codes"] == 1
    by_status = metrics["invoices_by_status"]
    assert isinstance(by_status, dict) and by_status["part_paid"] == 1
    assert check_billing(yard_store).status == "ok"
    billing.overdue_sweep(yard_store, actor="jo", as_of="2027-03-01")
    check = check_billing(yard_store)
    assert check.status == "warn" and "7500" in check.detail
    report = health_report(yard_store)
    checks = report["checks"]
    assert isinstance(checks, list)
    assert any(c["name"] == "billing" and c["status"] == "warn" for c in checks)
    report_metrics = report["metrics"]
    assert isinstance(report_metrics, dict)
    billing_metrics = report_metrics["billing"]
    assert isinstance(billing_metrics, dict)
    assert billing_metrics["overdue_cents"] == 7500


def test_audit_trail_for_billing_mutations(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    invoice = _issued(yard_store, int(str(owner["id"])))
    _pay(yard_store, str(invoice["ref"]), 10000)
    rows = yard_store.query(
        "SELECT action FROM audit_log WHERE entity_type IN ('invoice', 'payment')"
        " ORDER BY id"
    )
    actions = [str(row["action"]) for row in rows]
    assert actions == ["invoice.create", "invoice.issue", "payment.record",
                       "invoice.status"]
