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
