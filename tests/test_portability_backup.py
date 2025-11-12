"""Backup/restore: online copy, verify, overwrite guards."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from portability_fixtures import count_rows, fresh_store, seeded

from hoofline import portability
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_backup_and_verify(yard_store: Store, tmp_path: Path) -> None:
    seeded(yard_store)
    out = tmp_path / "yard-backup.db"
    record = portability.create_backup(yard_store, actor="jo", out_path=out)
    assert record["kind"] == "backup" and record["status"] == "verified"
    assert record["schema_version"] == 104 and record["byte_count"] > 0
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
