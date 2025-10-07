"""Portal tokens: hashed storage, scopes, expiry, revoke, rotate."""
from __future__ import annotations

import pytest
from tests.conftest import make_owner
from tests.portal_fixtures import first_page, make_token, page_refs

from hoofline import portal
from hoofline.errors import ConflictError, NotFoundError, ValidationError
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
    for over in ({"scopes": ()}, {"scopes": ("profile", "profile")},
                 {"scopes": ("admin",)}, {"ttl_days": 0}, {"ttl_days": 366},
                 {"label": "  "}, {"actor": ""}):
        with pytest.raises(ValidationError):
            make_token(yard_store, owner, **over)
    with pytest.raises(NotFoundError):
        make_token(yard_store, {"ref": "OWN-NOPE99"})
    prospect = make_owner(yard_store, "Pat Prospect", status="prospect")
    with pytest.raises(ConflictError, match="active owner"):
        make_token(yard_store, prospect)
    assert portal.list_tokens(yard_store, page=first_page())["total"] == 0
