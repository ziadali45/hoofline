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


def test_csv_bad_header_rejected(yard_store: Store, tmp_path: Path) -> None:
    path = write_csv(tmp_path / "owners.csv", "name,email\nPat,pat@example.com\n")
    with pytest.raises(ValidationError, match="csv header must be exactly"):
        portability.import_owners_csv(yard_store, actor="jo", path=path)


def test_csv_bad_row_fails_whole_file(yard_store: Store, tmp_path: Path) -> None:
    text = OWNERS_CSV + ",person,Bad Email,,not-an-email,,active\n"
    path = write_csv(tmp_path / "owners.csv", text)
    with pytest.raises(ValidationError, match="nothing inserted"):
        portability.import_owners_csv(yard_store, actor="jo", path=path)
    assert yard_store.query_one("SELECT COUNT(*) AS n FROM owners") == {"n": 0}
    failed = portability.list_imports(yard_store, page=Page(), status="failed")
    assert failed["total"] == 1
    run = portability.get_import(yard_store, failed["items"][0]["ref"])
    assert run["rows_total"] == 3 and run["rows_failed"] == 1
    assert run["detail"]["errors"][0]["line"] == 4


def test_csv_duplicate_and_lifecycle_rules(yard_store: Store, tmp_path: Path) -> None:
    dup = OWNERS_CSV + ",person,Pat Again,,pat@example.com,,active\n"
    with pytest.raises(ValidationError, match="nothing inserted"):
        portability.import_owners_csv(
            yard_store, actor="jo", path=write_csv(tmp_path / "dup.csv", dup))
    archived = OWNERS_CSV.replace(",active\n", ",archived\n")
    with pytest.raises(ValidationError, match="nothing inserted"):
        portability.import_owners_csv(
            yard_store, actor="jo", path=write_csv(tmp_path / "old.csv", archived))
    bad_height = HORSES_CSV.replace(",138,", ",tall,")
    with pytest.raises(ValidationError, match="nothing inserted"):
        portability.import_horses_csv(
            yard_store, actor="jo", path=write_csv(tmp_path / "h.csv", bad_height))


def test_csv_existing_email_skipped(yard_store: Store, tmp_path: Path) -> None:
    seeded(yard_store)
    text = ("ref,kind,display_name,legal_name,email,phone,status\n"
            ",person,Sam Clone,,sam@example.com,,active\n")
    result = portability.import_owners_csv(
        yard_store, actor="jo", path=write_csv(tmp_path / "owners.csv", text))
    assert result["rows_created"] == 0 and result["rows_skipped"] == 1
