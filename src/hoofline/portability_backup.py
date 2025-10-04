"""Backup, verify, and restore (migration 103).

Backups use the SQLite online-backup API, never a raw copy of a
live WAL database, and land at ``0600``. Verification opens the
file read-only (integrity, foreign keys, schema registry).
Restore refuses existing targets unless ``force`` is explicit.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from hoofline.errors import ConflictError, StorageError, ValidationError
from hoofline.portability_common import audit, backup_view, fetch, file_checksum, stamp
from hoofline.records import insert_meta_row, unique_ref
from hoofline.schema import current_version
from hoofline.store import Store
from hoofline.validation import require_actor

Row = dict[str, object]


def verify_backup(path: Path) -> Row:
    """Integrity/FK/schema report for one backup file; read-only."""
    checksum, size = file_checksum(path)
    uri = f"file:{path.resolve()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise ValidationError("backup is not a readable database", detail=str(exc)) from None
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()
        if integrity is None or str(integrity[0]) != "ok":
            detail = str(integrity[0]) if integrity else "none"
            raise ValidationError("backup integrity check failed", detail=detail)
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            raise ValidationError("backup has foreign key violations", detail=str(len(fk)))
        tables = {str(row[0]) for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "schema_migrations" not in tables:
            raise ValidationError("backup has no Hoofline schema registry", detail=str(path))
        version = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
        counts = {name: int(conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
                  for name in ("owners", "horses", "audit_log") if name in tables}
    except sqlite3.Error as exc:
        raise ValidationError("backup is not a readable database",
                              detail=str(exc)) from None
    finally:
        conn.close()
    return {"ok": True, "path": str(path), "checksum": checksum, "byte_count": size,
            "schema_version": int(version[0]) if version and version[0] else 0,
            "counts": counts}
