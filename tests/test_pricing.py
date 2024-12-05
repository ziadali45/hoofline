"""Price list: versioning by effective date, conflicts, listing."""

from __future__ import annotations

import pytest

from hoofline import billing
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _set(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "code": "FULL-LIVERY",
        "description": "Full livery",
        "unit_cents": 45000,
        "tax_bp": 1000,
        "effective_from": "2027-01-01",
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


def test_deactivate_price_falls_back_to_earlier_version(yard_store: Store) -> None:
    _set(yard_store)
    _set(yard_store, unit_cents=47000, effective_from="2027-06-01")
    retired = billing.deactivate_price(
        yard_store, actor="jo", code="FULL-LIVERY", effective_from="2027-06-01"
    )
    assert retired["active"] is False
    assert billing.get_price(yard_store, "FULL-LIVERY", on_date="2027-07-01")["unit_cents"] == 45000
    with pytest.raises(ConflictError):
        billing.deactivate_price(
            yard_store, actor="jo", code="FULL-LIVERY", effective_from="2027-06-01"
        )
    with pytest.raises(NotFoundError):
        billing.deactivate_price(
            yard_store, actor="jo", code="FULL-LIVERY", effective_from="2027-07-01"
        )


def test_list_prices_filters_sort_page(yard_store: Store) -> None:
    _set(yard_store)
    _set(
        yard_store,
        code="HAY",
        description="Hay bale",
        unit_cents=1200,
        tax_bp=0,
        effective_from="2027-01-01",
    )
    _set(yard_store, unit_cents=47000, effective_from="2027-06-01")
    billing.deactivate_price(yard_store, actor="jo", code="HAY", effective_from="2027-01-01")
    page = billing.list_prices(yard_store, page=Page(limit=2, offset=0), sort="-unit_cents")
    assert page["total"] == 3 and page["has_more"] is True
    items = page["items"]
    assert isinstance(items, list)
    assert [item["unit_cents"] for item in items] == [47000, 45000]
    active = billing.list_prices(yard_store, page=Page(), active=True)
    assert active["total"] == 2
    by_code = billing.list_prices(yard_store, page=Page(), code="hay")
    assert by_code["total"] == 1
    with pytest.raises(ValidationError):
        billing.list_prices(yard_store, page=Page(), sort="description")
