"""Audit list/verify/export incl. tamper detection and round-trip."""

from __future__ import annotations

import json

import pytest

from hoofline.access_users import add_user
from hoofline.audit_queries import (
    export_audit,
    get_audit_entry,
    list_audit,
    verify_audit,
    verify_export,
)
from hoofline.errors import NotFoundError, ValidationError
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


def test_export_round_trip(yard_store: Store) -> None:
    _seeded(yard_store)
    exported = export_audit(yard_store, actor="joh", entity_type="user")
    assert exported["rows"] == 2 and str(exported["ref"]).startswith("EXP-")
    lines = exported["lines"]
    assert isinstance(lines, list)
    assert verify_export(lines)["ok"] is True
    tampered = json.loads(lines[0])
    tampered["actor"] = "mallory"
    verdict = verify_export([json.dumps(tampered), *lines[1:]])
    assert verdict["ok"] is False and verdict["first_broken_id"] == tampered["id"]
    with pytest.raises(ValidationError, match="malformed"):
        verify_export(["not json"])
    recorded = yard_store.query_one("SELECT row_count FROM audit_exports")
    assert recorded is not None and recorded["row_count"] == 2

