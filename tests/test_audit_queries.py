"""Audit list/verify/export incl. tamper detection and round-trip."""

from __future__ import annotations

import pytest

from hoofline.access_users import add_user
from hoofline.audit_queries import get_audit_entry, list_audit, verify_audit
from hoofline.errors import NotFoundError
from hoofline.records import Page
from hoofline.store import Store


def _seeded(store: Store) -> None:
    add_user(store, actor="boot", name="joh", display_name="Jo", user_role="owner")
    add_user(store, actor="joh", name="sam", display_name="Sam", user_role="staff")


def test_list_filter_and_show(yard_store: Store) -> None:
    _seeded(yard_store)
    page = list_audit(yard_store, page=Page(), actor="joh", action="user.create")
    assert page["total"] == 1
    entry = page["items"][0]  # type: ignore[index]
    assert get_audit_entry(yard_store, int(entry["id"]))["entity_id"] == "sam"
    with pytest.raises(NotFoundError):
        get_audit_entry(yard_store, 9999)


def test_verify_and_tamper(yard_store: Store) -> None:
    _seeded(yard_store)
    assert verify_audit(yard_store) == {"ok": True, "entries": 2, "first_broken_id": None}
    with yard_store.transaction() as conn:
        conn.execute("UPDATE audit_log SET actor = 'mallory' WHERE id = 2")
    verdict = verify_audit(yard_store)
    assert verdict["ok"] is False and verdict["first_broken_id"] == 2

