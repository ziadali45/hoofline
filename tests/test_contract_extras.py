"""Contract extras: add, duplicate, remove, totals."""

import pytest
from tests.livery_fixtures import draft, seed

from hoofline.contract_extras import (
    add_service,
    list_services,
    remove_service,
    services_monthly_cents,
)
from hoofline.contracts import cancel_contract
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def ref_of(store: Store) -> str:
    horse_ref, owner_ref, _ = seed(store)
    return str(draft(store, horse_ref, owner_ref)["ref"])


def add(store: Store, ref: str, code: str = "CLIP", **over: object) -> dict:
    args: dict[str, object] = {
        "actor": "jo",
        "ref": ref,
        "code": code,
        "description": "Clipping",
        "qty": 2,
        "unit_cents": 2500,
        "effective_from": "2026-01-01",
    }
    args.update(over)
    return add_service(store, **args)  # type: ignore[arg-type]


def test_add_list_total_remove(yard_store: Store) -> None:
    ref = ref_of(yard_store)
    view = add(yard_store, ref, code="clip")
    assert view["code"] == "CLIP" and view["monthly_cents"] == 5000
    add(yard_store, ref, code="HOLD", description="Holding", qty=1, unit_cents=1000)
    assert services_monthly_cents(yard_store, ref) == 6000
    page = list_services(yard_store, ref=ref, page=Page())
    assert page["total"] == 2 and page["active_monthly_cents"] == 6000
    removed = remove_service(
        yard_store, actor="jo", ref=ref, code="CLIP", effective_to="2026-03-01"
    )
    assert removed["status"] == "removed"
    assert services_monthly_cents(yard_store, ref) == 1000
    again = add(yard_store, ref, effective_from="2026-03-01")
    assert again["status"] == "active"


def test_extra_rejections(yard_store: Store) -> None:
    ref = ref_of(yard_store)
    add(yard_store, ref)
    with pytest.raises(ConflictError, match="already exists"):
        add(yard_store, ref)
    with pytest.raises(ValidationError, match="code must be"):
        add(yard_store, ref, code="bad code!")
    with pytest.raises(ValidationError, match="before starts_on"):
        add(yard_store, ref, code="X1", effective_from="2025-12-01")
    with pytest.raises(NotFoundError):
        remove_service(yard_store, actor="jo", ref=ref, code="NOPE", effective_to="2026-03-01")
    cancel_contract(yard_store, actor="jo", ref=ref, reason="no longer needed")
    with pytest.raises(ConflictError, match="terminal"):
        add(yard_store, ref, code="LATE")
