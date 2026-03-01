"""Backup/restore: online copy, verify, overwrite guards."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from tests.portability_fixtures import count_rows, fresh_store, seeded

from hoofline import portability
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_backup_and_verify(yard_store: Store, tmp_path: Path) -> None:
    seeded(yard_store)
    out = tmp_path / "yard-backup.db"
    record = portability.create_backup(yard_store, actor="jo", out_path=out)
    assert record["kind"] == "backup" and record["status"] == "verified"
    assert record["schema_version"] == 119 and record["byte_count"] > 0
    assert record["counts"] == {"owners": 2, "horses": 2,
                                "audit_log": record["counts"]["audit_log"]}
    assert stat.S_IMODE(os.stat(out).st_mode) == 0o600
    report = portability.verify_backup(out)
    assert report["ok"] is True and report["checksum"] == record["checksum"]
    shown = portability.get_backup(yard_store, str(record["ref"]))
    assert shown["checksum"] == record["checksum"]
    with pytest.raises(ConflictError, match="already exists"):
        portability.create_backup(yard_store, actor="jo", out_path=out)


def test_restore_to_new_target(yard_store: Store, tmp_path: Path) -> None:
    refs = seeded(yard_store)
    backup = tmp_path / "backup.db"
    portability.create_backup(yard_store, actor="jo", out_path=backup)
    target = tmp_path / "restored.db"
    record = portability.restore_backup(
        yard_store, actor="ana", backup_path=backup, target_path=target)
    assert record["kind"] == "restore" and record["status"] == "restored"
    restored = fresh_store(target)
    try:
        assert count_rows(restored, "owners") == 2
        owner = restored.query_one("SELECT display_name FROM owners WHERE ref = ?",
                                   (refs["sam"],))
        assert owner == {"display_name": "Sam Reed"}
    finally:
        restored.close()
    listed = portability.list_backups(yard_store, page=Page(), kind="restore")
    assert listed["total"] == 1


def test_restore_guards(yard_store: Store, tmp_path: Path) -> None:
    seeded(yard_store)
    backup = tmp_path / "backup.db"
    portability.create_backup(yard_store, actor="jo", out_path=backup)
    existing = tmp_path / "existing.db"
    existing.write_text("keep me", encoding="utf-8")
    with pytest.raises(ConflictError, match="already exists"):
        portability.restore_backup(yard_store, actor="ana",
                                   backup_path=backup, target_path=existing)
    assert existing.read_text(encoding="utf-8") == "keep me"
    forced = portability.restore_backup(
        yard_store, actor="ana", backup_path=backup, target_path=existing,
        force=True)
    assert forced["status"] == "restored"
    with pytest.raises(ConflictError, match="open database"):
        portability.restore_backup(yard_store, actor="ana", backup_path=backup,
                                   target_path=yard_store.path, force=True)
    with pytest.raises(ConflictError, match="backup itself"):
        portability.restore_backup(yard_store, actor="ana", backup_path=backup,
                                   target_path=backup, force=True)


def test_verify_backup_rejects_garbage(tmp_path: Path) -> None:
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"this is not sqlite at all" * 10)
    with pytest.raises(ValidationError, match="backup"):
        portability.verify_backup(garbage)
    with pytest.raises(NotFoundError, match="not found"):
        portability.verify_backup(tmp_path / "missing.db")
