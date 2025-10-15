"""Shared portal fixtures: two owners, their horses, money, contracts.
Sam is the portal owner; Ana's rows exist to prove scoped views and
requests never leak another owner's data. Dates are fixed so token
expiry boundaries are exact.
"""
from __future__ import annotations

from tests.conftest import make_owner
from tests.notify_fixtures import owned_horse, seed_contract, seed_invoice

from hoofline import portal
from hoofline.records import Page
from hoofline.store import Store

STAMP = "2027-01-01T09:00:00Z"
ALL_SCOPES = ("profile", "horses", "invoices", "contracts", "requests")


def make_token(store: Store, owner: dict[str, object], **over: object) -> dict[str, object]:
    args: dict[str, object] = {"actor": "jo", "owner_ref": owner["ref"], "label": "phone",
                               "scopes": ALL_SCOPES, "ttl_days": 30, "at": STAMP}
    args.update(over)
    return portal.issue_token(store, **args)  # type: ignore[arg-type]


def portal_setup(store: Store) -> dict[str, object]:
    """Sam (portal owner) plus Ana, each with a horse and an invoice."""
    sam = make_owner(store, "Sam Reed", email="sam@example.com", phone="+447700900123")
    ana = make_owner(store, "Ana Ruiz", email="ana@example.com")
    amber = owned_horse(store, sam, "Amber")
    bella = owned_horse(store, ana, "Bella")
    seed_invoice(store, int(str(sam["id"])), ref="INV-SAM001", total_cents=12000,
                 paid_cents=2000)
    seed_invoice(store, int(str(sam["id"])), ref="INV-SAMDRF", status="draft",
                 total_cents=5000)
    seed_invoice(store, int(str(ana["id"])), ref="INV-ANA001", total_cents=99000)
    seed_contract(store, int(str(amber["id"])), int(str(sam["id"])), status="active")
    token = make_token(store, sam)
    return {"sam": sam, "ana": ana, "amber": amber, "bella": bella,
            "token": token, "raw": token["token"]}


def page_refs(page: dict[str, object]) -> list[object]:
    items = page["items"]
    assert isinstance(items, list)
    return [item["ref"] for item in items]


def first_page() -> Page:
    return Page(limit=100)
