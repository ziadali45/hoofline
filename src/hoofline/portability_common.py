"""Shared helpers for data portability (migrations 100-104).

Bundles are canonical JSON (sorted keys, compact separators), so
the same rows always hash to the same SHA-256 checksum. Files are
written atomically at ``0600`` and never overwritten silently.
Every run names its actor and audits in its transaction.
See ``docs/portability.md``.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path

from hoofline.errors import ConflictError, NotFoundError, StorageError, ValidationError
from hoofline.records import fetch_by, insert_meta_row, stamp, unique_ref
from hoofline.records import meta_view as meta
from hoofline.store import domain_audit
from hoofline.validation import require_choice, require_text

__all__ = ["meta", "stamp"]

BUNDLE_FORMAT = "hoofline-bundle"
BUNDLE_VERSION = 1
KINDS = ("owners", "horses", "yard")
SECTIONS: dict[str, tuple[str, ...]] = {
    "owners": ("owners",),
    "horses": ("horses",),
    "yard": ("owners", "horses"),
}
IMPORT_SOURCES = ("bundle", "csv_owners", "csv_horses")
IMPORT_STATUSES = ("preview", "applied", "failed")
BACKUP_KINDS = ("backup", "restore")
BACKUP_STATUSES = ("verified", "restored", "failed")
ENTITY_TYPES = ("owner", "horse")
ENTITY_TABLES = {"owner": "owners", "horse": "horses"}
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_CSV_ROWS = 10_000

audit = domain_audit("portability")


def canonical_json(value: object) -> str:
    """Deterministic JSON text: sorted keys, compact separators."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_checksum(path: Path) -> tuple[str, int]:
    """SHA-256 and byte count of one file, read in chunks."""
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
                size += len(chunk)
    except FileNotFoundError:
        raise NotFoundError("file not found", detail=str(path)) from None
    except OSError as exc:
        raise StorageError("cannot read file", detail=f"{path}: {exc}") from None
    return digest.hexdigest(), size


def read_limited(path: Path, label: str) -> bytes:
    """Read one import file whole, refusing oversize input loudly."""
    if not path.is_file():
        raise NotFoundError(f"{label} file not found", detail=str(path))
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise ValidationError(
            f"{label} file is too large", detail=f"{size} bytes, max {MAX_FILE_BYTES}"
        )
    try:
        return path.read_bytes()
    except OSError as exc:
        raise StorageError(f"cannot read {label} file", detail=str(exc)) from None


def write_atomic(path: Path, data: bytes, *, overwrite: bool = False) -> None:
    """Write ``data`` via a same-directory temp file, ``0600``.

    An existing target conflicts unless ``overwrite`` is explicit;
    a failed write leaves no partial file behind.
    """
    if path.exists() and not overwrite:
        raise ConflictError("output file already exists", detail=str(path))
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
        os.chmod(path, 0o600)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise StorageError("cannot write output file", detail=f"{path}: {exc}") from None


def _ints(row: dict[str, object], names: tuple[str, ...]) -> dict[str, object]:
    return {name: int(str(row[name])) for name in names}


def bundle_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "kind": str(row["kind"]),
        "format": str(row["format"]),
        "status": str(row["status"]),
        "file_name": str(row["file_name"]),
        "checksum": str(row["checksum"]),
        **_ints(row, ("byte_count", "row_count", "schema_version")),
        "exported_at": str(row["exported_at"]),
        "exported_by": str(row["exported_by"]),
        **meta(row),
    }


def section_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "section": str(row["section"]),
        "row_count": int(str(row["row_count"])),
        "checksum": str(row["checksum"]),
    }


def import_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "source": str(row["source"]),
        "status": str(row["status"]),
        "file_name": str(row["file_name"]),
        "checksum": str(row["checksum"]),
        **_ints(row, ("rows_total", "rows_created", "rows_skipped", "rows_failed")),
        "detail": json.loads(str(row["detail_json"])),
        **meta(row),
    }


def backup_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "kind": str(row["kind"]),
        "status": str(row["status"]),
        "file_name": str(row["file_name"]),
        "checksum": str(row["checksum"]),
        **_ints(row, ("byte_count", "schema_version")),
        "verified_at": str(row["verified_at"]),
        "detail": row["detail"],
        **meta(row),
    }


def search_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "entity_type": str(row["entity_type"]),
        "entity_ref": str(row["entity_ref"]),
        "title": str(row["title"]),
        "body": str(row["body"]),
        "indexed_at": str(row["updated_at"]),
        "indexed_by": str(row["updated_by"]),
    }


_TABLES = {"bundle": "export_bundles", "import": "import_runs", "backup": "backup_records"}


def fetch(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    """One recorded bundle/import/backup row by ref, or NotFound."""
    cleaned = require_text(ref, f"{entity} ref", max_length=20).upper()
    return fetch_by(conn, _TABLES[entity], "ref", entity, cleaned)


def record_import(
    conn: sqlite3.Connection,
    *,
    actor: str,
    at: str,
    source: str,
    status: str,
    file_name: str,
    checksum: str,
    counts: tuple[int, int, int, int],
    detail: dict[str, object],
) -> dict[str, object]:
    """Insert one import run; counts are total/created/skipped/failed."""
    require_choice(source, "source", IMPORT_SOURCES)
    require_choice(status, "status", IMPORT_STATUSES)
    if counts[0] != sum(counts[1:]):
        raise ValidationError("import counts must sum to rows_total", detail=str(counts))
    ref = unique_ref(conn, "import_runs", "IMP")
    insert_meta_row(
        conn,
        "import_runs",
        {
            "ref": ref,
            "source": source,
            "status": status,
            "file_name": file_name,
            "checksum": checksum,
            "rows_total": counts[0],
            "rows_created": counts[1],
            "rows_skipped": counts[2],
            "rows_failed": counts[3],
            "detail_json": canonical_json(detail),
        },
        actor,
        at=at,
    )
    audit(
        conn,
        actor,
        f"data.import.{status}",
        ref,
        {"source": source, "rows_total": counts[0], "rows_created": counts[1]},
        at,
    )
    return fetch(conn, "import", ref)


def normalize_tokens(*parts: object) -> str:
    """Lowercase alphanumeric tokens from text parts, space-joined."""
    tokens: list[str] = []
    for part in parts:
        if part is None:
            continue
        cleaned = "".join(ch if ch.isalnum() else " " for ch in str(part).lower())
        tokens.extend(cleaned.split())
    return " ".join(tokens)


def record_failed_import(
    conn: sqlite3.Connection,
    *,
    actor: str,
    at: str,
    source: str,
    file_name: str,
    checksum: str,
    total: int,
    failed: int,
    detail: dict[str, object],
) -> dict[str, object]:
    """Record a failed run; unattempted rows count as skipped."""
    return record_import(
        conn,
        actor=actor,
        at=at,
        source=source,
        status="failed",
        file_name=file_name,
        checksum=checksum,
        counts=(total, 0, total - failed, failed),
        detail=detail,
    )
