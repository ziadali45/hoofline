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
        store, actor="jo", owner_id=owner_id,
        period_start="2027-02-01", period_end="2027-03-01",
        lines=[billing.LineInput("LIVERY", "Livery", 100, total_cents)],
        terms_days=14,
    )
    return billing.issue_invoice(
        store, actor="jo", invoice_ref=str(draft["ref"]), issued_on="2027-02-01"
    )


def _pay(store: Store, ref: str, amount: int, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo", "invoice_ref": ref, "amount_cents": amount,
        "method": "transfer", "received_on": "2027-02-05",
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
