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
from hoofline.records import meta_view as meta
from hoofline.records import stamp, unique_ref
from hoofline.store import Store, domain_audit
from hoofline.validation import require_actor, require_choice, require_text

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
