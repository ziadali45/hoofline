"""Monthly livery generation: proration, idempotence, price codes."""

from __future__ import annotations

import pytest

from conftest import make_owner
from hoofline import billing
from hoofline.errors import ValidationError
from hoofline.store import Store


def test_generate_prorates_across_months(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    invoice = billing.generate_invoice(
        yard_store,
        actor="jo",
        owner_id=int(str(owner["id"])),
        contract_id=7,
        period_start="2028-01-15",
        period_end="2028-03-10",
        monthly_cents=31000,
        tax_bp=0,
        terms_days=14,
    )
    lines = invoice["lines"]
    assert isinstance(lines, list) and len(lines) == 3
    # Jan 17/31 of 31000 = 17000; Feb 29/29 = 31000; Mar 9/31 = 9000
    assert [line["amount_cents"] for line in lines] == [17000, 31000, 9000]
    assert invoice["total_cents"] == 57000
    assert invoice["kind"] == "livery" and invoice["contract_id"] == 7
    assert invoice["already_generated"] is False


def test_generate_twice_is_idempotent(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    first = billing.generate_invoice(
        yard_store,
        actor="jo",
        owner_id=owner_id,
        contract_id=7,
        period_start="2027-02-01",
        period_end="2027-03-01",
        monthly_cents=28000,
    )
    second = billing.generate_invoice(
        yard_store,
        actor="jo",
        owner_id=owner_id,
        contract_id=7,
        period_start="2027-02-01",
        period_end="2027-03-01",
        monthly_cents=99999,
    )
    assert second["ref"] == first["ref"]
    assert second["already_generated"] is True
    assert second["total_cents"] == first["total_cents"] == 28000
    other_contract = billing.generate_invoice(
        yard_store,
        actor="jo",
        owner_id=owner_id,
        contract_id=8,
        period_start="2027-02-01",
        period_end="2027-03-01",
        monthly_cents=28000,
    )
    assert other_contract["ref"] != first["ref"]


def test_generate_from_price_code_and_validation(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    billing.set_price(
        yard_store,
        actor="jo",
        code="FULL-LIVERY",
        description="Full livery",
        unit_cents=45000,
        tax_bp=1000,
        effective_from="2027-01-01",
    )
    invoice = billing.generate_invoice(
        yard_store,
        actor="jo",
        owner_id=owner_id,
        period_start="2027-02-01",
        period_end="2027-03-01",
        price_code="FULL-LIVERY",
    )
    assert invoice["subtotal_cents"] == 45000 and invoice["tax_cents"] == 4500
    with pytest.raises(ValidationError):
        billing.generate_invoice(
            yard_store,
            actor="jo",
            owner_id=owner_id,
            period_start="2027-03-01",
            period_end="2027-04-01",
        )
    with pytest.raises(ValidationError):
        billing.generate_invoice(
            yard_store,
            actor="jo",
            owner_id=owner_id,
            period_start="2027-03-01",
            period_end="2027-04-01",
            monthly_cents=1,
            price_code="FULL-LIVERY",
        )
