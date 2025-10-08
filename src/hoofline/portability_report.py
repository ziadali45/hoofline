"""Portability metrics and health invariants.

Broken invariants are errors: bundle sections that do not sum to
their bundle, import counts that do not sum, malformed checksums,
and search entries pointing at rows that no longer exist. A search
index missing current owners/horses is a warning -- the fix is one
rebuild command -- never silently called healthy.
"""

from __future__ import annotations

from hoofline.records import invariant_health, missing_health, scalar_int, tables_present, total
from hoofline.store import Store

_TABLES = ("export_bundles", "export_bundle_sections", "import_runs",
           "backup_records", "search_index_entries")


def _group(store: Store, sql: str) -> dict[str, int]:
    return {str(row["name"]): int(str(row["n"])) for row in store.query(sql)}


def portability_tables_present(store: Store) -> bool:
    return tables_present(store, _TABLES)


def portability_metrics(store: Store) -> dict[str, object]:
    """Aggregate portability counters for health/metrics reporting."""
    return {
        "bundles_total": total(store, "export_bundles"),
        "bundles_by_kind": _group(
            store, "SELECT kind AS name, COUNT(*) AS n FROM export_bundles"
            " GROUP BY kind"),
        "bundle_rows_total": scalar_int(
            store, "SELECT SUM(row_count) AS n FROM export_bundles"),
        "imports_total": total(store, "import_runs"),
        "imports_by_source": _group(
            store, "SELECT source AS name, COUNT(*) AS n FROM import_runs"
            " GROUP BY source"),
        "imports_by_status": _group(
            store, "SELECT status AS name, COUNT(*) AS n FROM import_runs"
            " GROUP BY status"),
        "imported_rows_total": scalar_int(
            store, "SELECT SUM(rows_created) AS n FROM import_runs"),
        "backups_total": total(store, "backup_records WHERE kind = 'backup'"),
        "restores_total": total(store, "backup_records WHERE kind = 'restore'"),
        "search_entries": total(store, "search_index_entries"),
        "search_by_type": _group(
            store, "SELECT entity_type AS name, COUNT(*) AS n"
            " FROM search_index_entries GROUP BY entity_type"),
        "search_missing": scalar_int(store, _MISSING_SQL),
        "broken_invariants": scalar_int(store, _BROKEN_SQL),
    }
