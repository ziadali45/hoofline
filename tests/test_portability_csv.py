"""CSV importers: exact headers, all-or-nothing, idempotent skips."""

from __future__ import annotations

from pathlib import Path

import pytest
from portability_fixtures import HORSES_CSV, OWNERS_CSV, seeded, write_csv

from hoofline import portability
from hoofline.errors import ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_import_owners_csv(yard_store: Store, tmp_path: Path) -> None:
    path = write_csv(tmp_path / "owners.csv", OWNERS_CSV)
    preview = portability.import_owners_csv(yard_store, actor="jo", path=path,
                                            dry_run=True)
    assert preview["status"] == "preview" and preview["rows_created"] == 2
    assert yard_store.query_one("SELECT COUNT(*) AS n FROM owners") == {"n": 0}
    applied = portability.import_owners_csv(yard_store, actor="jo", path=path)
    assert applied["status"] == "applied" and applied["rows_created"] == 2
    assert "OWN-ABC123" in applied["created_refs"]
    pat = yard_store.query_one(
        "SELECT * FROM owners WHERE email = 'pat@example.com'")
    assert pat is not None and pat["status"] == "active"
    assert str(pat["ref"]).startswith("OWN-")
    hits = portability.search_index(yard_store, "pat lane")
    assert hits["total"] == 1
    again = portability.import_owners_csv(yard_store, actor="jo", path=path)
    assert again["rows_created"] == 0 and again["rows_skipped"] == 2


def test_import_horses_csv(yard_store: Store, tmp_path: Path) -> None:
    path = write_csv(tmp_path / "horses.csv", HORSES_CSV)
    applied = portability.import_horses_csv(yard_store, actor="jo", path=path)
    assert applied["rows_created"] == 2
    assert "HRS-XYZ789" in applied["created_refs"]
    duke = yard_store.query_one("SELECT * FROM horses WHERE ref = 'HRS-XYZ789'")
    assert duke is not None and duke["height_cm"] == 175
    assert duke["status"] == "expected"
    again = portability.import_horses_csv(yard_store, actor="jo", path=path)
    assert again["rows_skipped"] == 2 and again["rows_created"] == 0
