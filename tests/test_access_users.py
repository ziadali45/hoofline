"""User accounts: creation, roles, last-owner protection."""

from __future__ import annotations

import pytest

from hoofline.access_users import add_user, get_user, list_users, set_user_active, set_user_role
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _owner(store: Store) -> dict[str, object]:
    return add_user(store, actor="boot", name="joh", display_name="Jo Hart", user_role="owner")


def test_add_and_get_user(yard_store: Store) -> None:
    created = _owner(yard_store)
    assert created["username"] == "joh" and created["is_active"] is True
    assert get_user(yard_store, "joh")["role"] == "owner"
    with pytest.raises(ConflictError):
        _owner(yard_store)
    with pytest.raises(NotFoundError):
        get_user(yard_store, "nobody")


@pytest.mark.parametrize("bad", ["Jo", "jo", "jo hart", "-joh", "x" * 33])
def test_username_rules(yard_store: Store, bad: str) -> None:
    with pytest.raises(ValidationError):
        add_user(yard_store, actor="boot", name=bad, display_name="X", user_role="staff")


def test_last_owner_cannot_be_demoted_or_deactivated(yard_store: Store) -> None:
    _owner(yard_store)
    with pytest.raises(ConflictError, match="last active owner"):
        set_user_role(yard_store, actor="joh", name="joh", user_role="manager")
    with pytest.raises(ConflictError, match="last active owner"):
        set_user_active(yard_store, actor="joh", name="joh", active=False)
    add_user(yard_store, actor="joh", name="ana", display_name="Ana", user_role="owner")
    demoted = set_user_role(yard_store, actor="ana", name="joh", user_role="manager")
    assert demoted["role"] == "manager"


def test_list_users_filters_and_sort(yard_store: Store) -> None:
    _owner(yard_store)
    add_user(yard_store, actor="joh", name="sam", display_name="Sam", user_role="viewer")
    page = list_users(yard_store, page=Page(limit=10), sort="-username")
    assert [item["username"] for item in page["items"]] == ["sam", "joh"]  # type: ignore[index]
    viewers = list_users(yard_store, page=Page(), user_role="viewer", active=True)
    assert viewers["total"] == 1
    with pytest.raises(ValidationError):
        list_users(yard_store, page=Page(), sort="password")
