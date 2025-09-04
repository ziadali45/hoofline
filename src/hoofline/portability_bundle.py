"""Export/import bundles with per-section checksums (100-102).

A bundle is one canonical-JSON file: header, rows without local
ids, per-section manifest (count + SHA-256), overall checksum.
Import preserves refs, skips unchanged rows, reports conflicts.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from hoofline.errors import ConflictError, ValidationError
from hoofline.portability_common import (
    BUNDLE_FORMAT,
    BUNDLE_VERSION,
    KINDS,
    SECTIONS,
    audit,
    bundle_view,
    canonical_json,
    fetch,
    import_view,
    read_limited,
    record_import,
    section_view,
    sha256_bytes,
    sha256_text,
    stamp,
    write_atomic,
)
from hoofline.portability_search import index_row
from hoofline.records import unique_ref
from hoofline.schema import SCHEMA_VERSION
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice

Row = dict[str, object]


def _section_rows(store: Store, section: str) -> list[Row]:
    rows = store.query(f"SELECT * FROM {section} ORDER BY ref")
    return [{key: value for key, value in row.items() if key != "id"}
            for row in rows]


def _manifest(sections: dict[str, list[Row]]) -> dict[str, Row]:
    return {name: {"row_count": len(rows),
                   "checksum": sha256_text(canonical_json(rows))}
            for name, rows in sections.items()}


def _overall(kind: str, sections: dict[str, list[Row]]) -> str:
    return sha256_text(canonical_json({"kind": kind, "sections": sections}))


def export_bundle(store: Store, *, actor: str, kind: str, out_path: Path,
                  at: str | None = None) -> Row:
    """Write one bundle file and record it with its manifest."""
    who, when = require_actor(actor), stamp(at)
    clean_kind = require_choice(kind, "kind", KINDS)
    sections = {name: _section_rows(store, name) for name in SECTIONS[clean_kind]}
    manifest = _manifest(sections)
    payload: Row = {
        "format": BUNDLE_FORMAT, "version": BUNDLE_VERSION, "kind": clean_kind,
        "schema_version": SCHEMA_VERSION, "exported_at": when,
        "exported_by": who, "sections": sections, "manifest": manifest,
        "checksum": _overall(clean_kind, sections),
    }
    data = (canonical_json(payload) + "\n").encode("utf-8")
    write_atomic(out_path, data)
    row_count = sum(len(rows) for rows in sections.values())
    try:
        with store.transaction() as conn:
            ref = unique_ref(conn, "export_bundles", "EXP")
            cursor = conn.execute(
                "INSERT INTO export_bundles (ref, kind, status, file_name,"
                " checksum, byte_count, row_count, schema_version,"
                " exported_at, exported_by, created_at, created_by,"
                " updated_at, updated_by) VALUES (?, ?, 'written', ?, ?,"
                " ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ref, clean_kind, out_path.name, payload["checksum"],
                 len(data), row_count, SCHEMA_VERSION, when, who,
                 when, who, when, who))
            for name, entry in manifest.items():
                conn.execute(
                    "INSERT INTO export_bundle_sections (bundle_id, section,"
                    " row_count, checksum, created_at, created_by,"
                    " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (cursor.lastrowid, name, entry["row_count"],
                     entry["checksum"], when, who, when, who))
            audit(conn, who, "data.export", ref,
                  {"kind": clean_kind, "rows": row_count}, when)
            row = fetch(conn, "bundle", ref)
    except Exception:
        out_path.unlink(missing_ok=True)
        raise
    return {**bundle_view(row), "path": str(out_path),
            "sections": [section_view({"section": name, **entry})
                         for name, entry in manifest.items()]}
