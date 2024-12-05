"""Payments and credit notes: allocation, overpay, bounce, apply."""

from __future__ import annotations

import pytest

from conftest import make_owner
from hoofline import billing
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _issued(store: Store, owner_id: int, total_cents: int = 10000) -> dict[str, object]:
    draft = billing.create_invoice(
        store,
        actor="jo",
        owner_id=owner_id,
        period_start="2027-02-01",
        period_end="2027-03-01",
        lines=[billing.LineInput("LIVERY", "Livery", 100, total_cents)],
        terms_days=14,
    )
    return billing.issue_invoice(
        store, actor="jo", invoice_ref=str(draft["ref"]), issued_on="2027-02-01"
    )


def _pay(store: Store, ref: str, amount: int, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "invoice_ref": ref,
        "amount_cents": amount,
        "method": "transfer",
        "received_on": "2027-02-05",
    }
    args.update(over)
    return billing.record_payment(store, **args)  # type: ignore[arg-type]


def test_part_payment_then_paid(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    invoice = _issued(yard_store, int(str(owner["id"])))
    ref = str(invoice["ref"])
    result = _pay(yard_store, ref, 4000)
    payment = result["payment"]
    assert isinstance(payment, dict) and str(payment["ref"]).startswith("PAY-")
    assert result["credit"] is None
    after = result["invoice"]
    assert isinstance(after, dict)
    assert after["status"] == "part_paid" and after["balance_cents"] == 6000
    result2 = _pay(yard_store, ref, 6000, received_on="2027-02-06")
    after2 = result2["invoice"]
    assert isinstance(after2, dict)
    assert after2["status"] == "paid" and after2["balance_cents"] == 0
    with pytest.raises(ConflictError):
        _pay(yard_store, ref, 1)


def test_overpayment_rejected_unless_to_credit(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    invoice = _issued(yard_store, owner_id)
    ref = str(invoice["ref"])
    with pytest.raises(ConflictError):
        _pay(yard_store, ref, 10001)
    result = _pay(yard_store, ref, 12500, to_credit=True)
    payment, credit, after = result["payment"], result["credit"], result["invoice"]
    assert isinstance(payment, dict) and payment["amount_cents"] == 10000
    assert isinstance(credit, dict) and credit["amount_cents"] == 2500
    assert str(credit["ref"]).startswith("CRN-")
    assert isinstance(after, dict) and after["status"] == "paid"
    statement = billing.statement(yard_store, owner_id=owner_id)
    assert statement["credit_remaining_cents"] == 2500
    assert statement["net_balance_cents"] == -2500


def test_payment_validation_and_draft_guard(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    draft = billing.create_invoice(
        yard_store,
        actor="jo",
        owner_id=owner_id,
        period_start="2027-02-01",
        period_end="2027-03-01",
        lines=[billing.LineInput("LIVERY", "Livery", 100, 10000)],
    )
    with pytest.raises(ConflictError):
        _pay(yard_store, str(draft["ref"]), 100)
    invoice = _issued(yard_store, owner_id)
    ref = str(invoice["ref"])
    with pytest.raises(ValidationError):
        _pay(yard_store, ref, 0)
    with pytest.raises(ValidationError):
        _pay(yard_store, ref, 100, method="bitcoin")
    with pytest.raises(ValidationError):
        _pay(yard_store, ref, 100, actor="")
    with pytest.raises(NotFoundError):
        _pay(yard_store, "INV-NOPE99", 100)


def test_clear_and_bounce_reopens_balance(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    invoice = _issued(yard_store, int(str(owner["id"])))
    ref = str(invoice["ref"])
    result = _pay(yard_store, ref, 10000, method="cheque")
    payment = result["payment"]
    assert isinstance(payment, dict)
    pay_ref = str(payment["ref"])
    with pytest.raises(ConflictError):
        billing.bounce_payment(
            yard_store,
            actor="jo",
            payment_ref=pay_ref,
            bounced_on="2027-02-07",
            reason="not cleared yet",
        )
    with pytest.raises(ConflictError):
        billing.clear_payment(yard_store, actor="jo", payment_ref=pay_ref, cleared_on="2027-02-04")
    cleared = billing.clear_payment(
        yard_store, actor="jo", payment_ref=pay_ref, cleared_on="2027-02-07"
    )
    assert cleared["status"] == "cleared"
    bounced = billing.bounce_payment(
        yard_store,
        actor="jo",
        payment_ref=pay_ref,
        bounced_on="2027-02-20",
        reason="insufficient funds",
    )
    assert bounced["status"] == "bounced"
    reopened = billing.get_invoice(yard_store, ref)
    assert reopened["paid_cents"] == 0 and reopened["balance_cents"] == 10000
    assert reopened["status"] == "overdue"  # due 2027-02-15, bounced after
    with pytest.raises(ConflictError):
        billing.clear_payment(yard_store, actor="jo", payment_ref=pay_ref, cleared_on="2027-02-21")


def test_credit_issue_apply_partial_then_full(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    invoice = _issued(yard_store, owner_id)
    ref = str(invoice["ref"])
    credit = billing.issue_credit(
        yard_store,
        actor="jo",
        owner_id=owner_id,
        amount_cents=6000,
        reason="goodwill",
        issued_on="2027-02-03",
    )
    credit_ref = str(credit["ref"])
    applied = billing.apply_credit(
        yard_store,
        actor="jo",
        credit_ref=credit_ref,
        invoice_ref=ref,
        amount_cents=2500,
        applied_on="2027-02-04",
    )
    assert applied["status"] == "issued" and applied["remaining_cents"] == 3500
    after = billing.get_invoice(yard_store, ref)
    assert after["credited_cents"] == 2500 and after["balance_cents"] == 7500
    assert after["status"] == "part_paid"
    applied2 = billing.apply_credit(
        yard_store,
        actor="jo",
        credit_ref=credit_ref,
        invoice_ref=ref,
        amount_cents=3500,
        applied_on="2027-02-05",
    )
    assert applied2["status"] == "applied" and applied2["remaining_cents"] == 0
    shown = billing.get_credit(yard_store, credit_ref)
    allocations = shown["allocations"]
    assert isinstance(allocations, list) and len(allocations) == 2
    assert sum(int(str(a["amount_cents"])) for a in allocations) == 6000


def test_credit_guards(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    other = make_owner(yard_store, name="Pat Doe")
    owner_id, other_id = int(str(owner["id"])), int(str(other["id"]))
    invoice = _issued(yard_store, owner_id)
    ref = str(invoice["ref"])
    credit = billing.issue_credit(
        yard_store,
        actor="jo",
        owner_id=owner_id,
        amount_cents=5000,
        reason="goodwill",
        issued_on="2027-02-03",
    )
    credit_ref = str(credit["ref"])
    with pytest.raises(ConflictError):  # more than the credit remainder
        billing.apply_credit(
            yard_store,
            actor="jo",
            credit_ref=credit_ref,
            invoice_ref=ref,
            amount_cents=5001,
            applied_on="2027-02-04",
        )
    big = billing.issue_credit(
        yard_store,
        actor="jo",
        owner_id=owner_id,
        amount_cents=20000,
        reason="big",
        issued_on="2027-02-03",
    )
    with pytest.raises(ConflictError):  # more than the invoice balance
        billing.apply_credit(
            yard_store,
            actor="jo",
            credit_ref=str(big["ref"]),
            invoice_ref=ref,
            amount_cents=10001,
            applied_on="2027-02-04",
        )
    foreign = billing.issue_credit(
        yard_store,
        actor="jo",
        owner_id=other_id,
        amount_cents=100,
        reason="other owner",
        issued_on="2027-02-03",
    )
    with pytest.raises(ConflictError):  # owner mismatch
        billing.apply_credit(
            yard_store,
            actor="jo",
            credit_ref=str(foreign["ref"]),
            invoice_ref=ref,
            amount_cents=100,
            applied_on="2027-02-04",
        )
    with pytest.raises(ConflictError):  # source invoice of another owner
        billing.issue_credit(
            yard_store,
            actor="jo",
            owner_id=other_id,
            amount_cents=100,
            reason="wrong",
            issued_on="2027-02-03",
            invoice_ref=ref,
        )
    with pytest.raises(ValidationError):
        billing.issue_credit(
            yard_store,
            actor="jo",
            owner_id=owner_id,
            amount_cents=0,
            reason="zero",
            issued_on="2027-02-03",
        )


def test_payment_and_credit_lists(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    invoice = _issued(yard_store, owner_id)
    ref = str(invoice["ref"])
    _pay(yard_store, ref, 3000, method="cash")
    _pay(yard_store, ref, 2000, method="card", received_on="2027-02-06")
    assert billing.list_payments(yard_store, page=Page())["total"] == 2
    assert (
        billing.list_payments(yard_store, page=Page(), invoice_ref=ref, method="cash")["total"] == 1
    )
    assert billing.list_payments(yard_store, page=Page(), status="recorded")["total"] == 2
    billing.issue_credit(
        yard_store,
        actor="jo",
        owner_id=owner_id,
        amount_cents=500,
        reason="goodwill",
        issued_on="2027-02-03",
    )
    assert (
        billing.list_credits(yard_store, page=Page(), owner_id=owner_id, status="issued")["total"]
        == 1
    )
    with pytest.raises(ValidationError):
        billing.list_payments(yard_store, page=Page(), sort="method")
    with pytest.raises(NotFoundError):
        billing.get_payment(yard_store, "PAY-NOPE99")
    with pytest.raises(NotFoundError):
        billing.get_credit(yard_store, "CRN-NOPE99")
