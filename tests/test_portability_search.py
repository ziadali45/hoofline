"""Search index: rebuild, token-AND query, health staleness."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.conftest import make_owner
from tests.portability_fixtures import export_yard, seeded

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


def test_health_warns_until_index_rebuilt(yard_store: Store, tmp_path: Path) -> None:
    seeded(yard_store)
    health = portability.portability_health(yard_store)
    assert health["status"] == "warn" and "4 rows not indexed" in health["detail"]
    portability.rebuild_search_index(yard_store, actor="jo")
    assert portability.portability_health(yard_store)["status"] == "ok"
    make_owner(yard_store, "New Person")
    assert portability.portability_health(yard_store)["status"] == "warn"
    export_yard(yard_store, tmp_path / "yard.json")
    metrics = portability.portability_metrics(yard_store)
    assert metrics["bundles_total"] == 1 and metrics["bundle_rows_total"] == 5
    assert metrics["search_entries"] == 4 and metrics["search_missing"] == 1
    assert metrics["broken_invariants"] == 0


def test_health_errors_on_stale_entry(yard_store: Store) -> None:
    seeded(yard_store)
    portability.rebuild_search_index(yard_store, actor="jo")
    with yard_store.transaction() as conn:
        conn.execute(
            "INSERT INTO search_index_entries (entity_type, entity_ref, title,"
            " body, created_at, created_by, updated_at, updated_by) VALUES"
            " ('owner', 'OWN-GHOST1', 'Ghost', 'ghost',"
            " '2027-01-01T00:00:00Z', 'jo', '2027-01-01T00:00:00Z', 'jo')"
        )
    health = portability.portability_health(yard_store)
    assert health["status"] == "error"
    assert "invariant" in health["detail"]
    portability.rebuild_search_index(yard_store, actor="jo")
    assert portability.portability_health(yard_store)["status"] == "ok"
