"""Search index: rebuild, token-AND query, health staleness."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import make_owner
from portability_fixtures import export_yard, seeded

from hoofline import portability
from hoofline.errors import ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_rebuild_and_search(yard_store: Store) -> None:
    refs = seeded(yard_store)
    result = portability.rebuild_search_index(yard_store, actor="jo")
    assert result == {**result, "owners": 2, "horses": 2, "entries": 4}
    hits = portability.search_index(yard_store, "sam reed")
    assert [hit["entity_ref"] for hit in hits["items"]] == [refs["sam"]]
    by_ref = portability.search_index(yard_store, refs["amber"].lower())
    assert by_ref["items"][0]["entity_ref"] == refs["amber"]
    horses = portability.search_index(yard_store, "bay", entity_type="horse")
    assert [hit["title"] for hit in horses["items"]] == ["Amber"]
    owners = portability.search_index(yard_store, "example", entity_type="owner")
    assert owners["total"] == 2
    none = portability.search_index(yard_store, "zebra")
    assert none["total"] == 0 and none["items"] == []
    again = portability.rebuild_search_index(yard_store, actor="jo")
    assert again["entries"] == 4


def test_search_validation_and_paging(yard_store: Store) -> None:
    seeded(yard_store)
    portability.rebuild_search_index(yard_store, actor="jo")
    with pytest.raises(ValidationError, match="searchable token"):
        portability.search_index(yard_store, "!!!")
    with pytest.raises(ValidationError, match="sort must be one of"):
        portability.search_index(yard_store, "sam", sort="body")
    page = portability.search_index(yard_store, "example", page=Page(limit=1))
    assert page["total"] == 2 and len(page["items"]) == 1
    assert page["has_more"] is True
