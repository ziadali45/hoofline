"""Bundles: export manifest, checksum verify, tamper detection."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from conftest import make_owner
from portability_fixtures import export_yard, fresh_store, seeded, tamper

from hoofline import portability
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store, verify_chain


def test_export_records_bundle_and_sections(yard_store: Store, tmp_path: Path) -> None:
    refs = seeded(yard_store)
    out = tmp_path / "yard.json"
    bundle = export_yard(yard_store, out)
    assert bundle["kind"] == "yard" and bundle["row_count"] == 4
    assert bundle["status"] == "written" and len(str(bundle["checksum"])) == 64
    assert {s["section"]: s["row_count"] for s in bundle["sections"]} == {
        "owners": 2, "horses": 2}
    assert stat.S_IMODE(os.stat(out).st_mode) == 0o600
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["format"] == "hoofline-bundle" and payload["version"] == 1
    assert payload["schema_version"] == 104
    assert {row["ref"] for row in payload["sections"]["owners"]} == {
        refs["sam"], refs["acme"]}
    assert all("id" not in row for rows in payload["sections"].values()
               for row in rows)
    shown = portability.get_bundle(yard_store, str(bundle["ref"]))
    assert shown["checksum"] == bundle["checksum"]
    assert len(shown["sections"]) == 2
    audit = yard_store.query("SELECT * FROM audit_log ORDER BY id")
    assert verify_chain(audit) is True
    assert audit[-1]["action"] == "data.export"


def test_export_refuses_overwrite_and_bad_kind(yard_store: Store, tmp_path: Path) -> None:
    seeded(yard_store)
    out = tmp_path / "owners.json"
    portability.export_bundle(yard_store, actor="jo", kind="owners", out_path=out)
    with pytest.raises(ConflictError, match="already exists"):
        portability.export_bundle(yard_store, actor="jo", kind="owners", out_path=out)
    with pytest.raises(ValidationError, match="kind must be one of"):
        portability.export_bundle(yard_store, actor="jo", kind="all",
                                  out_path=tmp_path / "x.json")
    listed = portability.list_bundles(yard_store, page=Page())
    assert listed["total"] == 1



def test_verify_bundle_ok_and_tamper_detected(yard_store: Store, tmp_path: Path) -> None:
    seeded(yard_store)
    out = tmp_path / "yard.json"
    export_yard(yard_store, out)
    report = portability.verify_bundle(out)
    assert report["ok"] is True and report["kind"] == "yard"
    assert report["sections"]["owners"]["row_count"] == 2
    tamper(out, lambda p: p["sections"]["owners"][0].update(
        {"display_name": "Mallory"}))
    with pytest.raises(ValidationError, match="section checksum mismatch"):
        portability.verify_bundle(out)


def test_verify_rejects_garbage_and_missing(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    with pytest.raises(ValidationError, match="invalid bundle"):
        portability.verify_bundle(bad)
    with pytest.raises(NotFoundError, match="not found"):
        portability.verify_bundle(tmp_path / "missing.json")


def test_import_bundle_round_trip_and_idempotent(
        yard_store: Store, tmp_path: Path) -> None:
    refs = seeded(yard_store)
    out = tmp_path / "yard.json"
    export_yard(yard_store, out)
    target = fresh_store(tmp_path / "other.db")
    try:
        preview = portability.import_bundle(target, actor="ana", path=out,
                                            dry_run=True)
        assert preview["status"] == "preview" and preview["rows_created"] == 4
        assert target.query_one("SELECT COUNT(*) AS n FROM owners") == {"n": 0}
        applied = portability.import_bundle(target, actor="ana", path=out)
        assert applied["status"] == "applied" and applied["rows_created"] == 4
        assert set(applied["created_refs"]) == set(refs.values())
        again = portability.import_bundle(target, actor="ana", path=out)
        assert again["rows_created"] == 0 and again["rows_skipped"] == 4
        assert again["rows_failed"] == 0
        owner = target.query_one("SELECT * FROM owners WHERE ref = ?",
                                 (refs["sam"],))
        assert owner is not None and owner["email"] == "sam@example.com"
        hits = portability.search_index(target, "amber")
        assert [hit["entity_ref"] for hit in hits["items"]] == [refs["amber"]]
    finally:
        target.close()


def test_import_conflict_skip_and_fail(yard_store: Store, tmp_path: Path) -> None:
    refs = seeded(yard_store)
    out = tmp_path / "yard.json"
    export_yard(yard_store, out)
    with yard_store.transaction() as conn:
        conn.execute("UPDATE owners SET display_name = 'Samuel' WHERE ref = ?",
                     (refs["sam"],))
    skipped = portability.import_bundle(yard_store, actor="ana", path=out)
    assert skipped["rows_created"] == 0 and skipped["rows_skipped"] == 3
    assert skipped["rows_failed"] == 1
    assert skipped["failed"][0]["ref"] == refs["sam"]
    with pytest.raises(ConflictError, match="import conflict"):
        portability.import_bundle(yard_store, actor="ana", path=out,
                                  on_conflict="fail")
    runs = portability.list_imports(yard_store, page=Page(), status="failed")
    assert runs["total"] == 1
    owner = yard_store.query_one("SELECT display_name FROM owners WHERE ref = ?",
                                 (refs["sam"],))
    assert owner == {"display_name": "Samuel"}


def test_import_email_clash_reported(yard_store: Store, tmp_path: Path) -> None:
    refs = seeded(yard_store)
    out = tmp_path / "owners.json"
    portability.export_bundle(yard_store, actor="jo", kind="owners", out_path=out)
    target = fresh_store(tmp_path / "other.db")
    try:
        make_owner(target, "Other Sam", email="sam@example.com")
        result = portability.import_bundle(target, actor="ana", path=out)
        assert result["rows_created"] == 1 and result["rows_failed"] == 1
        assert "email belongs to" in result["failed"][0]["reason"]
        assert result["failed"][0]["ref"] == refs["sam"]
    finally:
        target.close()
