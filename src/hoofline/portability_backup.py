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
        tables = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "schema_migrations" not in tables:
            raise ValidationError("backup has no Hoofline schema registry", detail=str(path))
        version = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
        counts = {
            name: int(conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
            for name in ("owners", "horses", "audit_log")
            if name in tables
        }
    except sqlite3.Error as exc:
        raise ValidationError("backup is not a readable database", detail=str(exc)) from None
    finally:
        conn.close()
    return {
        "ok": True,
        "path": str(path),
        "checksum": checksum,
        "byte_count": size,
        "schema_version": int(version[0]) if version and version[0] else 0,
        "counts": counts,
    }


def _record(
    store: Store,
    *,
    actor: str,
    at: str,
    kind: str,
    status: str,
    path: Path,
    report: Row,
    detail: str,
) -> Row:
    with store.transaction() as conn:
        ref = unique_ref(conn, "backup_records", "BAK")
        insert_meta_row(
            conn,
            "backup_records",
            {
                "ref": ref,
                "kind": kind,
                "status": status,
                "file_name": path.name,
                "checksum": report["checksum"],
                "byte_count": report["byte_count"],
                "schema_version": report["schema_version"],
                "verified_at": at,
                "detail": detail,
            },
            actor,
            at=at,
        )
        audit(
            conn,
            actor,
            f"data.{kind}",
            ref,
            {"file_name": path.name, "schema_version": report["schema_version"]},
            at,
        )
        row = fetch(conn, "backup", ref)
    return {**backup_view(row), "path": str(path), "counts": report["counts"]}


def create_backup(store: Store, *, actor: str, out_path: Path, at: str | None = None) -> Row:
    """Online-backup the open database, verify it, record it."""
    who, when = require_actor(actor), stamp(at)
    if out_path.exists():
        raise ConflictError("backup file already exists", detail=str(out_path))
    if out_path.resolve() == store.path.resolve():
        raise ConflictError("backup target is the open database", detail=str(out_path))
    try:
        _copy_db(store.conn, out_path)
        report = verify_backup(out_path)
        if int(str(report["schema_version"])) != current_version(store):
            raise StorageError("backup schema version does not match source")
    except (OSError, sqlite3.Error) as exc:
        out_path.unlink(missing_ok=True)
        raise StorageError("backup failed", detail=str(exc)) from None
    except Exception:
        out_path.unlink(missing_ok=True)
        raise
    return _record(
        store,
        actor=who,
        at=when,
        kind="backup",
        status="verified",
        path=out_path,
        report=report,
        detail="online backup verified",
    )


def _copy_db(source: sqlite3.Connection, target: Path) -> None:
    """Online-backup ``source`` into a fresh ``0600`` file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    dest = sqlite3.connect(str(target))
    try:
        source.backup(dest)
    finally:
        dest.close()
    os.chmod(target, 0o600)


def restore_backup(store: Store, *, actor: str, backup_path: Path,
                   target_path: Path, force: bool = False,
                   at: str | None = None) -> Row:
    """Restore a verified backup to a new target, then record it.

    The open database is never the target: restoring over it would
    need the process stopped, so that is a conflict, not a flag.
    """
    who, when = require_actor(actor), stamp(at)
    report = verify_backup(backup_path)
    if target_path.resolve() == store.path.resolve():
        raise ConflictError("restore target is the open database",
                            detail=str(target_path))
    if target_path.resolve() == backup_path.resolve():
        raise ConflictError("restore target is the backup itself",
                            detail=str(target_path))
    if target_path.exists() and not force:
        raise ConflictError("restore target already exists; pass force",
                            detail=str(target_path))
    if target_path.exists():
        for suffix in ("", "-wal", "-shm"):
            Path(f"{target_path}{suffix}").unlink(missing_ok=True)
    source = sqlite3.connect(f"file:{backup_path.resolve()}?mode=ro", uri=True)
    try:
        _copy_db(source, target_path)
    except (OSError, sqlite3.Error) as exc:
        target_path.unlink(missing_ok=True)
        raise StorageError("restore failed", detail=str(exc)) from None
    finally:
        source.close()
    restored = verify_backup(target_path)
    if restored["counts"] != report["counts"]:
        raise StorageError("restored counts do not match backup")
    return _record(store, actor=who, at=when, kind="restore",
                   status="restored", path=target_path, report=restored,
                   detail=f"restored from {backup_path.name}")
