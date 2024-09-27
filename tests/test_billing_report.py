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
