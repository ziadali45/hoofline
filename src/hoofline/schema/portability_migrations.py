"""Data portability migrations 100-104 (group 18).

Export bundles record one written JSON bundle (``EXP-`` ref) plus a
per-section manifest row carrying that section's row count and
SHA-256 checksum, so a bundle can be verified section by section
without trusting its own header. Import runs (``IMP-``) record every
bundle or CSV import attempt -- preview, applied, or failed -- with
created/skipped/failed counts that always sum to the rows seen.
Backup records (``BAK-``) cover backups and restores, each with the
file checksum verified at the time. The search index is a plain
table of normalized owner/horse tokens, rebuildable at any time.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table

_SHA = "CHECK (length(checksum) = 64)"

PORTABILITY_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        100,
        "export_bundles",
        _table(
            "export_bundles",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "kind TEXT NOT NULL CHECK (kind IN ('owners', 'horses', 'yard')), "
            "format TEXT NOT NULL DEFAULT 'json' CHECK (format IN ('json')), "
            "status TEXT NOT NULL DEFAULT 'written' "
            "CHECK (status IN ('written', 'verified')), "
            "file_name TEXT NOT NULL, checksum TEXT NOT NULL " + _SHA + ", "
            "byte_count INTEGER NOT NULL CHECK (byte_count > 0), "
            "row_count INTEGER NOT NULL CHECK (row_count >= 0), "
            "schema_version INTEGER NOT NULL CHECK (schema_version > 0), "
            "exported_at TEXT NOT NULL, exported_by TEXT NOT NULL, " + _META,
            "CREATE INDEX idx_bundles_kind ON export_bundles (kind, exported_at)",
            "CREATE INDEX idx_bundles_checksum ON export_bundles (checksum)",
        ),
    ),
    Migration(
        101,
        "export_bundle_sections",
        _table(
            "export_bundle_sections",
            "id INTEGER PRIMARY KEY, "
            "bundle_id INTEGER NOT NULL REFERENCES export_bundles (id), "
            "section TEXT NOT NULL CHECK (section IN ('owners', 'horses')), "
            "row_count INTEGER NOT NULL CHECK (row_count >= 0), "
            "checksum TEXT NOT NULL " + _SHA + ", " + _META + ", "
            "UNIQUE (bundle_id, section)",
            "CREATE INDEX idx_bundle_sections ON export_bundle_sections "
            "(section, bundle_id)",
        ),
    ),
    Migration(
        102,
        "import_runs",
        _table(
            "import_runs",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "source TEXT NOT NULL CHECK (source IN "
            "('bundle', 'csv_owners', 'csv_horses')), "
            "status TEXT NOT NULL CHECK (status IN "
            "('preview', 'applied', 'failed')), "
            "file_name TEXT NOT NULL, checksum TEXT NOT NULL " + _SHA + ", "
            "rows_total INTEGER NOT NULL CHECK (rows_total >= 0), "
            "rows_created INTEGER NOT NULL CHECK (rows_created >= 0), "
            "rows_skipped INTEGER NOT NULL CHECK (rows_skipped >= 0), "
            "rows_failed INTEGER NOT NULL CHECK (rows_failed >= 0), "
            "detail_json TEXT NOT NULL DEFAULT '{}', " + _META + ", "
            "CHECK (rows_total = rows_created + rows_skipped + rows_failed)",
            "CREATE INDEX idx_import_runs_source ON import_runs (source, status)",
            "CREATE INDEX idx_import_runs_checksum ON import_runs (checksum)",
        ),
    ),
    Migration(
        103,
        "backup_records",
        _table(
            "backup_records",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "kind TEXT NOT NULL CHECK (kind IN ('backup', 'restore')), "
            "status TEXT NOT NULL CHECK (status IN "
            "('verified', 'restored', 'failed')), "
            "file_name TEXT NOT NULL, checksum TEXT NOT NULL " + _SHA + ", "
            "byte_count INTEGER NOT NULL CHECK (byte_count > 0), "
            "schema_version INTEGER NOT NULL CHECK (schema_version > 0), "
            "verified_at TEXT NOT NULL, detail TEXT, " + _META,
            "CREATE INDEX idx_backup_records_kind ON backup_records "
            "(kind, status, verified_at)",
            "CREATE INDEX idx_backup_records_checksum ON backup_records (checksum)",
        ),
    ),
    Migration(
        104,
        "search_index_entries",
        _table(
            "search_index_entries",
            "id INTEGER PRIMARY KEY, "
            "entity_type TEXT NOT NULL CHECK (entity_type IN ('owner', 'horse')), "
            "entity_ref TEXT NOT NULL, title TEXT NOT NULL, "
            "body TEXT NOT NULL, " + _META + ", "
            "UNIQUE (entity_type, entity_ref)",
            "CREATE INDEX idx_search_entries_type ON search_index_entries "
            "(entity_type, title)",
            "CREATE INDEX idx_search_entries_ref ON search_index_entries (entity_ref)",
        ),
    ),
)
