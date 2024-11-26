"""Invoices: creation, lines, totals, issue, void, generation."""

from __future__ import annotations

import pytest

from conftest import make_owner
from hoofline import billing
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _invoice(store: Store, owner_id: int, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "owner_id": owner_id,
        "period_start": "2027-02-01",
        "period_end": "2027-03-01",
        "lines": [billing.LineInput("LIVERY", "February livery", 100, 45000, tax_bp=1000)],
        "terms_days": 14,
    }
    args.update(over)
    return billing.create_invoice(store, **args)  # type: ignore[arg-type]


def _issued(store: Store, owner_id: int, **over: object) -> dict[str, object]:
    draft = _invoice(store, owner_id, **over)
    return billing.issue_invoice(
        store, actor="jo", invoice_ref=str(draft["ref"]), issued_on="2027-02-01"
    )


def test_create_invoice_totals_from_lines(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    invoice = _invoice(yard_store, int(str(owner["id"])))
    assert str(invoice["ref"]).startswith("INV-")
    assert invoice["status"] == "draft"
    assert invoice["subtotal_cents"] == 45000
    assert invoice["tax_cents"] == 4500
    assert invoice["total_cents"] == 49500
    assert invoice["balance_cents"] == 49500
    lines = invoice["lines"]
    assert isinstance(lines, list) and lines[0]["tax_bp"] == 1000


def test_create_invoice_validation(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    with pytest.raises(NotFoundError):
        _invoice(yard_store, 999)
    with pytest.raises(ValidationError):
        _invoice(yard_store, owner_id, lines=[])
    with pytest.raises(ValidationError):
        _invoice(yard_store, owner_id, period_end="2027-02-01")
    with pytest.raises(ValidationError):
        _invoice(yard_store, owner_id, actor=" ")
    with pytest.raises(ValidationError):
        _invoice(yard_store, owner_id, contract_id=0)


def test_add_line_and_price_line_recompute_totals(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    invoice = _invoice(yard_store, int(str(owner["id"])))
    ref = str(invoice["ref"])
    billing.set_price(
        yard_store,
        actor="jo",
        code="HAY",
        description="Hay bale",
        unit_cents=1200,
        tax_bp=0,
        effective_from="2027-01-01",
    )
    updated = billing.add_price_line(
        yard_store,
        actor="jo",
        invoice_ref=ref,
        code="HAY",
        qty_x100=250,
        on_date="2027-02-10",
    )
    assert updated["subtotal_cents"] == 45000 + 3000
    discounted = billing.add_line(
        yard_store,
        actor="jo",
        invoice_ref=ref,
        line=billing.LineInput("EXTRAS", "Extras", 100, 10000, tax_bp=2000, discount_bp=1000),
    )
    assert discounted["subtotal_cents"] == 48000 + 9000
    assert discounted["tax_cents"] == 4500 + 1800
    assert discounted["total_cents"] == 57000 + 6300
    with pytest.raises(NotFoundError):
        billing.add_price_line(
            yard_store,
            actor="jo",
            invoice_ref=ref,
            code="HAY",
            qty_x100=100,
            on_date="2026-01-01",
        )


def test_add_line_rejected_after_issue(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    invoice = _issued(yard_store, int(str(owner["id"])))
    with pytest.raises(ConflictError):
        billing.add_line(
            yard_store,
            actor="jo",
            invoice_ref=str(invoice["ref"]),
            line=billing.LineInput("X", "x", 100, 100),
        )


def test_issue_stamps_due_from_terms(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    invoice = _issued(yard_store, int(str(owner["id"])))
    assert invoice["status"] == "issued"
    assert invoice["issued_on"] == "2027-02-01"
    assert invoice["due_on"] == "2027-02-15"
    assert invoice["terms_days"] == 14
    with pytest.raises(ConflictError):
        billing.issue_invoice(
            yard_store,
            actor="jo",
            invoice_ref=str(invoice["ref"]),
            issued_on="2027-02-02",
        )


def test_issue_terms_from_setting_or_loud_failure(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    draft = _invoice(yard_store, owner_id, terms_days=None)
    with pytest.raises(ValidationError, match="billing_terms_days"):
        billing.issue_invoice(
            yard_store,
            actor="jo",
            invoice_ref=str(draft["ref"]),
            issued_on="2027-02-01",
        )
    billing.set_billing_setting(yard_store, actor="jo", key="billing_terms_days", value=30)
    issued = billing.issue_invoice(
        yard_store, actor="jo", invoice_ref=str(draft["ref"]), issued_on="2027-02-01"
    )
    assert issued["due_on"] == "2027-03-03"
    explicit = _invoice(yard_store, owner_id, terms_days=None)
    issued2 = billing.issue_invoice(
        yard_store,
        actor="jo",
        invoice_ref=str(explicit["ref"]),
        issued_on="2027-02-01",
        terms_days=0,
    )
    assert issued2["due_on"] == "2027-02-01"


def test_void_draft_and_issued_with_credit_note(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    draft = _invoice(yard_store, owner_id)
    voided = billing.void_invoice(
        yard_store,
        actor="jo",
        invoice_ref=str(draft["ref"]),
        reason="raised in error",
        voided_on="2027-02-02",
    )
    assert voided["status"] == "void" and voided["void_reason"] == "raised in error"
    issued = _issued(yard_store, owner_id)
    voided2 = billing.void_invoice(
        yard_store,
        actor="jo",
        invoice_ref=str(issued["ref"]),
        reason="horse left",
        voided_on="2027-02-03",
    )
    assert voided2["status"] == "void"
    assert voided2["credited_cents"] == voided2["total_cents"]
    assert voided2["balance_cents"] == 0
    credits = billing.list_credits(yard_store, page=Page(), owner_id=owner_id)
    items = credits["items"]
    assert isinstance(items, list) and len(items) == 1
    assert items[0]["status"] == "applied"
    assert items[0]["amount_cents"] == issued["total_cents"]
    with pytest.raises(ConflictError):
        billing.void_invoice(
            yard_store,
            actor="jo",
            invoice_ref=str(issued["ref"]),
            reason="again",
            voided_on="2027-02-04",
        )


def test_void_with_payment_blocked(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    issued = _issued(yard_store, int(str(owner["id"])))
    billing.record_payment(
        yard_store,
        actor="jo",
        invoice_ref=str(issued["ref"]),
        amount_cents=1000,
        method="cash",
        received_on="2027-02-05",
    )
    with pytest.raises(ConflictError):
        billing.void_invoice(
            yard_store,
            actor="jo",
            invoice_ref=str(issued["ref"]),
            reason="nope",
            voided_on="2027-02-06",
        )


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


def test_list_invoices_filters(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    owner_id = int(str(owner["id"]))
    _invoice(yard_store, owner_id, contract_id=7)
    _issued(yard_store, owner_id, contract_id=8)
    assert billing.list_invoices(yard_store, page=Page())["total"] == 2
    assert billing.list_invoices(yard_store, page=Page(), status="draft")["total"] == 1
    assert billing.list_invoices(yard_store, page=Page(), contract_id=8)["total"] == 1
    assert (
        billing.list_invoices(yard_store, page=Page(), owner_id=owner_id, kind="manual")["total"]
        == 2
    )
    with pytest.raises(ValidationError):
        billing.list_invoices(yard_store, page=Page(), sort="owner_id")
    with pytest.raises(NotFoundError):
        billing.get_invoice(yard_store, "INV-NOPE99")
