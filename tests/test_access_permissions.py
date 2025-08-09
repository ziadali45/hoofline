"""Seeding, grants, and permission checks incl. audited denial."""

from __future__ import annotations

import pytest

from hoofline.access_permissions import (
    check_permission,
    grant_permission,
    list_permissions,
    require_permission,
    revoke_permission,
    seed_permissions,
)
from hoofline.access_users import add_user, set_user_active
from hoofline.errors import ConflictError, PermissionDeniedError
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


def test_grant_revoke_and_viewer_guard(yard_store: Store) -> None:
    _seeded(yard_store)
    with pytest.raises(ConflictError, match="read-only"):
        grant_permission(yard_store, actor="joh", for_role="viewer", code="horse.create")
    grant_permission(yard_store, actor="joh", for_role="staff", code="invoice.issue")
    assert check_permission(yard_store, actor="sam", code="invoice.issue")["allowed"]
    revoke_permission(yard_store, actor="joh", for_role="staff", code="invoice.issue")
    assert not check_permission(yard_store, actor="sam", code="invoice.issue")["allowed"]


def test_bootstrap_and_inactive(yard_store: Store) -> None:
    verdict = check_permission(yard_store, actor="anyone", code="user.manage")
    assert verdict["allowed"] and "bootstrap" in str(verdict["reason"])
    _seeded(yard_store)
    set_user_active(yard_store, actor="joh", name="sam", active=False)
    assert not check_permission(yard_store, actor="sam", code="horse.read")["allowed"]

