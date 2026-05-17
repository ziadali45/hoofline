"""Portal tokens: hashed storage, scopes, expiry, revoke, rotate."""

from __future__ import annotations

import pytest
from tests.conftest import make_owner
from tests.portal_fixtures import STAMP, first_page, make_token, page_refs

from hoofline import portal
from hoofline.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from hoofline.store import Store


def test_issue_returns_raw_once_and_stores_only_hash(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    issued = make_token(yard_store, owner, scopes=("invoices", "profile"))
    raw = str(issued["token"])
    assert raw.startswith("hpt_") and len(raw) > 30
    assert issued["scopes"] == ["profile", "invoices"]  # canonical order
    assert issued["expires_at"] == "2027-01-31T09:00:00Z"
    assert "token_hash" not in issued
    row = yard_store.query_one("SELECT token_hash FROM portal_tokens")
    assert row is not None and row["token_hash"] == portal.hash_token(raw)
    assert raw not in str(row)
    shown = portal.get_token(yard_store, str(issued["ref"]).lower())
    assert "token" not in shown and "token_hash" not in shown
    listed = portal.list_tokens(yard_store, page=first_page())
    assert page_refs(listed) == [issued["ref"]]
    assert all("token" not in item for item in listed["items"])  # type: ignore[union-attr]


def test_issue_validation_and_owner_state(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    for over in (
        {"scopes": ()},
        {"scopes": ("profile", "profile")},
        {"scopes": ("admin",)},
        {"ttl_days": 0},
        {"ttl_days": 366},
        {"label": "  "},
        {"actor": ""},
    ):
        with pytest.raises(ValidationError):
            make_token(yard_store, owner, **over)
    with pytest.raises(NotFoundError):
        make_token(yard_store, {"ref": "OWN-NOPE99"})
    prospect = make_owner(yard_store, "Pat Prospect", status="prospect")
    with pytest.raises(ConflictError, match="active owner"):
        make_token(yard_store, prospect)
    assert portal.list_tokens(yard_store, page=first_page())["total"] == 0


def test_authenticate_scopes_and_use_counting(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    issued = make_token(yard_store, owner, scopes=("horses",))
    raw = str(issued["token"])
    who = portal.authenticate(yard_store, raw, scope="horses", at=STAMP)
    assert who == {"owner_ref": owner["ref"], "token_ref": issued["ref"], "scopes": ["horses"]}
    with pytest.raises(PermissionDeniedError) as denied:
        portal.authenticate(yard_store, raw, scope="invoices", at=STAMP)
    assert denied.value.detail == "missing_scope"
    with pytest.raises(PermissionDeniedError) as unknown:
        portal.authenticate(yard_store, "hpt_not-a-real-token-value", at=STAMP)
    assert unknown.value.detail == "unknown_token"
    shown = portal.get_token(yard_store, str(issued["ref"]))
    assert (shown["use_count"], shown["last_used_at"]) == (1, STAMP)
    access = portal.list_access(yard_store, page=first_page(), sort="at")
    assert [item["result"] for item in access["items"]] == [  # type: ignore[union-attr]
        "allowed",
        "denied",
        "denied",
    ]
    assert all("hpt_" not in str(item) for item in access["items"])  # type: ignore[union-attr]


def test_expiry_boundary_and_sweep(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    issued = make_token(yard_store, owner, ttl_days=1)
    raw = str(issued["token"])
    portal.authenticate(yard_store, raw, at="2027-01-02T08:59:59Z")
    with pytest.raises(PermissionDeniedError) as expired:
        portal.authenticate(yard_store, raw, at="2027-01-02T09:00:00Z")
    assert expired.value.detail == "expired"
    assert portal.portal_health(yard_store, at="2027-01-02T09:00:00Z")["status"] == "warn"
    swept = portal.expire_tokens(yard_store, actor="jo", at="2027-01-02T09:00:00Z")
    assert swept == {"expired": 1, "refs": [issued["ref"]], "at": "2027-01-02T09:00:00Z"}
    assert portal.expire_tokens(yard_store, actor="jo", at="2027-01-03T09:00:00Z")["expired"] == 0
    assert portal.get_token(yard_store, str(issued["ref"]))["status"] == "expired"
    with pytest.raises(ConflictError, match="already expired"):
        portal.revoke_token(
            yard_store, actor="jo", ref=str(issued["ref"]), reason="late", at="2027-01-03T09:00:00Z"
        )


def test_revoke_and_rotate(yard_store: Store) -> None:
    owner = make_owner(yard_store)
    issued = make_token(yard_store, owner, scopes=("profile", "requests"))
    rotated = portal.rotate_token(
        yard_store, actor="jo", ref=str(issued["ref"]), ttl_days=7, at="2027-01-05T09:00:00Z"
    )
    assert rotated["rotated_from"] == issued["ref"]
    assert rotated["scopes"] == ["profile", "requests"]
    assert rotated["token"] != issued["token"]
    assert portal.get_token(yard_store, str(issued["ref"]))["status"] == "revoked"
    with pytest.raises(PermissionDeniedError) as denied:
        portal.authenticate(yard_store, str(issued["token"]), at="2027-01-05T10:00:00Z")
    assert denied.value.detail == "revoked"
    portal.authenticate(yard_store, str(rotated["token"]), at="2027-01-05T10:00:00Z")
    revoked = portal.revoke_token(
        yard_store,
        actor="jo",
        ref=str(rotated["ref"]),
        reason="lost phone",
        at="2027-01-06T09:00:00Z",
    )
    assert (revoked["status"], revoked["revoked_by"], revoked["revoke_reason"]) == (
        "revoked",
        "jo",
        "lost phone",
    )
    with pytest.raises(ConflictError, match="already revoked"):
        portal.rotate_token(
            yard_store, actor="jo", ref=str(rotated["ref"]), at="2027-01-06T10:00:00Z"
        )
    actions = [
        row["action"]
        for row in yard_store.query(
            "SELECT action FROM audit_log WHERE entity_type = 'portal' ORDER BY id"
        )
    ]
    assert actions == [
        "portal.token.issue",
        "portal.token.revoke",
        "portal.token.rotate",
        "portal.token.revoke",
    ]
