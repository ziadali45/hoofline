"""Bundles: export manifest, checksum verify, tamper detection."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from portability_fixtures import export_yard, seeded

from hoofline import portability
from hoofline.errors import ConflictError, ValidationError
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

