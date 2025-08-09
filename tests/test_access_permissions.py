"""Seeding, grants, and permission checks incl. audited denial."""

from __future__ import annotations

import pytest

from hoofline.access_permissions import (
    check_permission,
    list_permissions,
    require_permission,
    seed_permissions,
)
from hoofline.access_users import add_user
from hoofline.errors import PermissionDeniedError
from hoofline.store import Store


def _seeded(store: Store) -> None:
    add_user(store, actor="boot", name="joh", display_name="Jo", user_role="owner")
    add_user(store, actor="joh", name="sam", display_name="Sam", user_role="staff")
    add_user(store, actor="joh", name="vic", display_name="Vic", user_role="viewer")
    seed_permissions(store, actor="joh")


def test_seed_is_idempotent(yard_store: Store) -> None:
    _seeded(yard_store)
    again = seed_permissions(yard_store, actor="joh")
    assert again == {"permissions_added": 0, "grants_added": 0}
    catalog = list_permissions(yard_store, for_role="viewer")
    assert catalog["total"] > 0
    assert all(str(item["code"]).endswith(".read") for item in catalog["items"])  # type: ignore[union-attr]


def test_matrix_checks(yard_store: Store) -> None:
    _seeded(yard_store)
    assert check_permission(yard_store, actor="sam", code="horse.create")["allowed"]
    assert not check_permission(yard_store, actor="sam", code="invoice.issue")["allowed"]
    assert not check_permission(yard_store, actor="vic", code="horse.create")["allowed"]
    assert check_permission(yard_store, actor="vic", code="horse.read")["allowed"]
    assert check_permission(yard_store, actor="joh", code="user.manage")["allowed"]
    assert not check_permission(yard_store, actor="ghost", code="horse.read")["allowed"]


def test_denial_is_audited_and_typed(yard_store: Store) -> None:
    _seeded(yard_store)
    with pytest.raises(PermissionDeniedError) as caught:
        require_permission(yard_store, actor="vic", code="invoice.issue")
    assert caught.value.exit_code == 5
    rows = yard_store.query("SELECT action FROM audit_log WHERE action = 'auth.denied'")
    assert len(rows) == 1

