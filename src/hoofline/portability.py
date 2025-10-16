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
from hoofline.portability_csv import HORSE_COLUMNS, OWNER_COLUMNS
from hoofline.portability_csv import import_horses_csv, import_owners_csv
from hoofline.portability_report import portability_health, portability_metrics
from hoofline.portability_search import rebuild_search_index, search_index
from hoofline.records import Page, choice_filters, filtered_page
from hoofline.store import Store

__all__ = [
    "BACKUP_KINDS", "BACKUP_STATUSES", "ENTITY_TYPES", "HORSE_COLUMNS",
    "IMPORT_SOURCES", "IMPORT_STATUSES", "KINDS", "OWNER_COLUMNS",
    "create_backup", "export_bundle", "get_backup", "get_bundle",
    "get_import", "import_bundle", "import_horses_csv", "import_owners_csv",
    "list_backups", "list_bundles", "list_imports", "portability_health",
    "portability_metrics", "rebuild_search_index", "restore_backup",
    "search_index", "verify_backup", "verify_bundle",
]

_SORTS = {"ref": "ref", "created_at": "created_at", "file_name": "file_name"}


_Filters = tuple[tuple[str, str | None, tuple[str, ...]], ...]
_View = Callable[[dict[str, object]], dict[str, object]]


def _list(store: Store, table: str, view: _View, filters: _Filters,
          page: Page, sort: str) -> dict[str, object]:
    clauses, params = choice_filters(filters)
    return filtered_page(store, table=table, clauses=clauses, params=params,
                         page=page, sort=sort, sorts=_SORTS, view=view)
