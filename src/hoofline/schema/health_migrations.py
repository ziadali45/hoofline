"""Health block migrations 40-44 (group 7: visits and health records).

Kept beside :mod:`hoofline.schema.migrations` so that module stays
within the file-size budget; the registry there wraps these specs in
``Migration`` objects, in order. ``horse_id`` and ``bill_owner_id``
are plain positive integers with no foreign key: the horses/owners
blocks were built in parallel and billing (group 5) has not merged,
so a billed visit records a ``pending_invoice`` amount instead of
inventing an invoice row.
"""

from __future__ import annotations

_META = (
    "created_at TEXT NOT NULL, created_by TEXT NOT NULL, "
    "updated_at TEXT NOT NULL, updated_by TEXT NOT NULL"
)


def _table(name: str, columns: str, *indexes: str) -> tuple[str, ...]:
    return (f"CREATE TABLE {name} ({columns})", *indexes)


# (version, name, statements) specs; see module docstring.
HEALTH_MIGRATION_SPECS: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (
        40,
        "professionals",
        _table(
            "professionals",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "kind TEXT NOT NULL CHECK (kind IN ('farrier', 'vet', 'dentist', 'physio')), "
            "name TEXT NOT NULL, practice TEXT, phone TEXT, email TEXT, "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'archived')), " + _META,
            "CREATE UNIQUE INDEX idx_professionals_email ON professionals (email) "
            "WHERE email IS NOT NULL",
            "CREATE INDEX idx_professionals_kind ON professionals (kind, status, name)",
            "CREATE INDEX idx_professionals_name ON professionals (name, id)",
        ),
    ),
)
