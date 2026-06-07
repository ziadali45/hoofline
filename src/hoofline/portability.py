"""Facade re-exporting the data portability surface (100-104).

See ``docs/portability.md``.
"""

from __future__ import annotations

from collections.abc import Callable

from hoofline.portability_backup import create_backup, restore_backup, verify_backup
from hoofline.portability_bundle import export_bundle, import_bundle, verify_bundle
from hoofline.portability_common import (
    BACKUP_KINDS,
    BACKUP_STATUSES,
    ENTITY_TYPES,
    IMPORT_SOURCES,
    IMPORT_STATUSES,
    KINDS,
    backup_view,
    bundle_view,
    fetch,
    import_view,
    section_view,
)
from hoofline.portability_csv import (
    HORSE_COLUMNS,
    OWNER_COLUMNS,
    import_horses_csv,
    import_owners_csv,
)
from hoofline.portability_report import portability_health, portability_metrics
from hoofline.portability_search import rebuild_search_index, search_index
from hoofline.records import Page, choice_filters, filtered_page
from hoofline.store import Store

__all__ = [
    "BACKUP_KINDS",
    "BACKUP_STATUSES",
    "ENTITY_TYPES",
    "HORSE_COLUMNS",
    "IMPORT_SOURCES",
    "IMPORT_STATUSES",
    "KINDS",
    "OWNER_COLUMNS",
    "create_backup",
    "export_bundle",
    "get_backup",
    "get_bundle",
    "get_import",
    "import_bundle",
    "import_horses_csv",
    "import_owners_csv",
    "list_backups",
    "list_bundles",
    "list_imports",
    "portability_health",
    "portability_metrics",
    "rebuild_search_index",
    "restore_backup",
    "search_index",
    "verify_backup",
    "verify_bundle",
]

_SORTS = {"ref": "ref", "created_at": "created_at", "file_name": "file_name"}


_Filters = tuple[tuple[str, str | None, tuple[str, ...]], ...]
_View = Callable[[dict[str, object]], dict[str, object]]


def _list(
    store: Store, table: str, view: _View, filters: _Filters, page: Page, sort: str
) -> dict[str, object]:
    clauses, params = choice_filters(filters)
    return filtered_page(
        store,
        table=table,
        clauses=clauses,
        params=params,
        page=page,
        sort=sort,
        sorts=_SORTS,
        view=view,
    )


def list_bundles(store: Store, *, page: Page, sort: str = "created_at",
                 kind: str | None = None) -> dict[str, object]:
    return _list(store, "export_bundles", bundle_view,
                 (("kind", kind, KINDS),), page, sort)


def get_bundle(store: Store, ref: str) -> dict[str, object]:
    """One bundle with its section manifest rows."""
    row = fetch(store.conn, "bundle", ref)
    sections = store.query(
        "SELECT * FROM export_bundle_sections WHERE bundle_id = ?"
        " ORDER BY section", (row["id"],))
    return {**bundle_view(row),
            "sections": [section_view(section) for section in sections]}


def list_imports(store: Store, *, page: Page, sort: str = "created_at",
                 source: str | None = None,
                 status: str | None = None) -> dict[str, object]:
    return _list(store, "import_runs", import_view,
                 (("source", source, IMPORT_SOURCES),
                  ("status", status, IMPORT_STATUSES)), page, sort)


def get_import(store: Store, ref: str) -> dict[str, object]:
    return import_view(fetch(store.conn, "import", ref))


def list_backups(store: Store, *, page: Page, sort: str = "created_at",
                 kind: str | None = None,
                 status: str | None = None) -> dict[str, object]:
    return _list(store, "backup_records", backup_view,
                 (("kind", kind, BACKUP_KINDS),
                  ("status", status, BACKUP_STATUSES)), page, sort)


def get_backup(store: Store, ref: str) -> dict[str, object]:
    return backup_view(fetch(store.conn, "backup", ref))
