"""Professionals: add/show/list/update/archive and duplicate rules."""

from __future__ import annotations

import pytest

from hoofline import health_records as health
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def make_pro(store: Store, name: str = "Pat Farrier", **over: object) -> dict[str, object]:
    args: dict[str, object] = {"actor": "jo", "kind": "farrier", "name": name}
    args.update(over)
    return health.add_professional(store, **args)  # type: ignore[arg-type]


def test_add_and_show_professional(yard_store: Store) -> None:
    pro = make_pro(yard_store, practice="Hoof Co", phone="+441234567890",
                   email="Pat@Example.COM")
    assert str(pro["ref"]).startswith("PRO-")
    assert pro["email"] == "pat@example.com"
    assert pro["status"] == "active"
    assert health.get_professional(yard_store, str(pro["ref"])) == pro


def test_add_rejects_blank_actor_and_bad_contact(yard_store: Store) -> None:
    with pytest.raises(ValidationError, match="actor"):
        make_pro(yard_store, actor="  ")
    with pytest.raises(ValidationError, match="phone"):
        make_pro(yard_store, phone="012345")
    with pytest.raises(ValidationError, match="email"):
        make_pro(yard_store, email="pat@nodot")
    with pytest.raises(ValidationError, match="kind"):
        make_pro(yard_store, kind="groom")


def test_duplicate_email_and_name_practice_conflict(yard_store: Store) -> None:
    make_pro(yard_store, practice="Hoof Co", email="pat@example.com")
    with pytest.raises(ConflictError, match="email"):
        make_pro(yard_store, "Other Pat", email="PAT@example.com")
    with pytest.raises(ConflictError, match="name and practice"):
        make_pro(yard_store, practice="Hoof Co")
    # Same name at a different practice is a different professional.
    other = make_pro(yard_store, practice="Other Co")
    assert other["practice"] == "Other Co"


def test_list_filter_sort_and_page(yard_store: Store) -> None:
    make_pro(yard_store, "Zoe Vet", kind="vet")
    make_pro(yard_store, "Amy Farrier")
    make_pro(yard_store, "Ben Dentist", kind="dentist")
    page = health.list_professionals(yard_store, page=Page(limit=2), sort="name")
    assert page["total"] == 3 and page["has_more"] is True
    items = page["items"]
    assert isinstance(items, list)
    assert [item["name"] for item in items] == ["Amy Farrier", "Ben Dentist"]
    vets = health.list_professionals(yard_store, page=Page(), kind="vet")
    assert vets["total"] == 1
    with pytest.raises(ValidationError, match="sort"):
        health.list_professionals(yard_store, page=Page(), sort="email")
    with pytest.raises(NotFoundError):
        health.get_professional(yard_store, "PRO-ZZZZZZ")


def test_update_and_archive_professional(yard_store: Store) -> None:
    pro = make_pro(yard_store)
    ref = str(pro["ref"])
    updated = health.update_professional(
        yard_store, actor="jo", ref=ref, phone="+441234567890"
    )
    assert updated["phone"] == "+441234567890"
    assert updated["name"] == pro["name"]
    with pytest.raises(ValidationError, match="at least one"):
        health.update_professional(yard_store, actor="jo", ref=ref)
    with pytest.raises(ValidationError, match="name"):
        health.update_professional(yard_store, actor="jo", ref=ref, name=" ")
    archived = health.archive_professional(yard_store, actor="jo", ref=ref)
    assert archived["status"] == "archived"
    with pytest.raises(ConflictError, match="archived -> archived"):
        health.archive_professional(yard_store, actor="jo", ref=ref)
    with pytest.raises(ConflictError, match="archived"):
        health.update_professional(yard_store, actor="jo", ref=ref, name="New")
    rows = yard_store.query(
        "SELECT action FROM audit_log WHERE entity_type = 'professional' ORDER BY id"
    )
    assert [row["action"] for row in rows] == [
        "professional.add",
        "professional.update",
        "professional.archive",
    ]
