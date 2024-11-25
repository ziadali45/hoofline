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
