"""Owners service: creation rules, uniqueness, listing."""

import pytest

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.owners import add_owner, get_owner, list_owners
from hoofline.records import Page
from hoofline.store import Store


def _add(store: Store, name: str = "Sam Reed", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo", "kind": "person", "display_name": name, "legal_name": None,
        "email": None, "phone": None, "status": "active",
    }
    args.update(over)
    return add_owner(store, **args)  # type: ignore[arg-type]


def test_add_person_normalizes_and_audits(yard_store: Store) -> None:
    owner = _add(yard_store, email="Sam@Example.COM", phone="+442071234567")
    assert str(owner["ref"]).startswith("OWN-")
    assert owner["email"] == "sam@example.com"
    assert owner["status"] == "active" and owner["created_by"] == "jo"
    audit = yard_store.query("SELECT action, entity_id FROM audit_log")
    assert audit == [{"action": "owner.add", "entity_id": owner["ref"]}]


def test_business_requires_legal_and_person_rejects_it(yard_store: Store) -> None:
    with pytest.raises(ValidationError, match="requires legal"):
        _add(yard_store, kind="business")
    with pytest.raises(ValidationError, match="must not set legal"):
        _add(yard_store, legal_name="Sam Ltd")
    biz = _add(yard_store, "Acme Livery", kind="business", legal_name="Acme Ltd")
    assert biz["legal_name"] == "Acme Ltd"


def test_duplicate_email_conflicts_across_owners(yard_store: Store) -> None:
    _add(yard_store, email="sam@example.com")
    with pytest.raises(ConflictError, match="another owner"):
        _add(yard_store, "Other", email="SAM@example.com")
    _add(yard_store, "No Mail")
    _add(yard_store, "Also No Mail")  # null emails never clash


def test_add_rejects_bad_status_phone_and_blank_actor(yard_store: Store) -> None:
    with pytest.raises(ValidationError):
        _add(yard_store, status="suspended")
    with pytest.raises(ValidationError):
        _add(yard_store, phone="07123456789")
    with pytest.raises(ValidationError):
        _add(yard_store, actor="  ")


def test_get_missing_and_malformed_ref(yard_store: Store) -> None:
    with pytest.raises(NotFoundError):
        get_owner(yard_store, "OWN-ABC123")
    with pytest.raises(ValidationError):
        get_owner(yard_store, "HRS-ABC123")
