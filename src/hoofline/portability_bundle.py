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
