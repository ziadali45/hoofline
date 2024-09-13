"""Price list: versioning by effective date, conflicts, listing."""

from __future__ import annotations

import pytest

from hoofline import billing
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _set(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo", "code": "FULL-LIVERY", "description": "Full livery",
        "unit_cents": 45000, "tax_bp": 1000, "effective_from": "2027-01-01",
    }
    args.update(over)
    return billing.set_price(store, **args)  # type: ignore[arg-type]


def test_set_and_get_price_by_date(yard_store: Store) -> None:
    _set(yard_store)
    _set(yard_store, unit_cents=47000, effective_from="2027-06-01")
    assert billing.get_price(yard_store, "FULL-LIVERY", on_date="2027-01-01")["unit_cents"] == 45000
    assert billing.get_price(yard_store, "full-livery", on_date="2027-05-31")["unit_cents"] == 45000
    assert billing.get_price(yard_store, "FULL-LIVERY", on_date="2027-06-01")["unit_cents"] == 47000
    with pytest.raises(NotFoundError):
        billing.get_price(yard_store, "FULL-LIVERY", on_date="2026-12-31")
    with pytest.raises(NotFoundError):
        billing.get_price(yard_store, "NOPE", on_date="2027-06-01")


def test_set_price_conflicts_and_validation(yard_store: Store) -> None:
    _set(yard_store)
    with pytest.raises(ConflictError):
        _set(yard_store, unit_cents=1)
    with pytest.raises(ValidationError):
        _set(yard_store, actor="  ", effective_from="2027-02-01")
    with pytest.raises(ValidationError):
        _set(yard_store, unit_cents=-1, effective_from="2027-02-01")
    with pytest.raises(ValidationError):
        _set(yard_store, tax_bp=10001, effective_from="2027-02-01")
    with pytest.raises(ValidationError):
        _set(yard_store, code="bad code!", effective_from="2027-02-01")
    with pytest.raises(ValidationError):
        _set(yard_store, effective_from="2027-13-01")
