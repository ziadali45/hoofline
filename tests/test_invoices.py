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
        "actor": "jo", "owner_id": owner_id,
        "period_start": "2027-02-01", "period_end": "2027-03-01",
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
