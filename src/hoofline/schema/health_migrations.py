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


def _programme_tables(
    stem: str, label: str, record_columns: str
) -> tuple[str, ...]:
    """Programme + dose-record tables for vaccination or worming."""
    programmes = _table(
        f"{stem}_programmes",
        "id INTEGER PRIMARY KEY, horse_id INTEGER NOT NULL CHECK (horse_id > 0), "
        f"{label} TEXT NOT NULL, "
        "interval_days INTEGER NOT NULL CHECK (interval_days BETWEEN 1 AND 3650), "
        "last_on TEXT, next_due_on TEXT NOT NULL, "
        "status TEXT NOT NULL DEFAULT 'active' "
        "CHECK (status IN ('active', 'archived')), " + _META
        + f", UNIQUE (horse_id, {label})",
        f"CREATE INDEX idx_{stem}_prog_due ON {stem}_programmes "
        "(status, next_due_on, horse_id)",
    )
    records = _table(
        f"{stem}_records",
        f"id INTEGER PRIMARY KEY, programme_id INTEGER NOT NULL "
        f"REFERENCES {stem}_programmes (id), "
        "horse_id INTEGER NOT NULL CHECK (horse_id > 0), "
        f"{label} TEXT NOT NULL, given_on TEXT NOT NULL, "
        + record_columns
        + ", "
        + _META,
        f"CREATE INDEX idx_{stem}_records_horse ON {stem}_records "
        "(horse_id, given_on, id)",
        f"CREATE INDEX idx_{stem}_records_prog ON {stem}_records "
        "(programme_id, given_on, id)",
    )
    return programmes + records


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
    (
        41,
        "visits",
        _table(
            "visits",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "horse_id INTEGER NOT NULL CHECK (horse_id > 0), "
            "professional_id INTEGER NOT NULL REFERENCES professionals (id), "
            "scheduled_at TEXT NOT NULL, ends_at TEXT NOT NULL, "
            "duration_min INTEGER NOT NULL CHECK (duration_min BETWEEN 1 AND 1440), "
            "kind TEXT NOT NULL CHECK (kind IN ('routine', 'emergency', 'followup')), "
            "status TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN "
            "('scheduled', 'confirmed', 'completed', 'cancelled', 'no_show')), "
            "findings TEXT, cost_cents INTEGER CHECK (cost_cents IS NULL OR cost_cents >= 0), "
            "completed_at TEXT, next_due_on TEXT, "
            "interval_days INTEGER CHECK (interval_days IS NULL OR interval_days >= 1), "
            "bill_requested INTEGER NOT NULL DEFAULT 0 CHECK (bill_requested IN (0, 1)), "
            "bill_owner_id INTEGER CHECK (bill_owner_id IS NULL OR bill_owner_id > 0), "
            "billed_cents INTEGER CHECK (billed_cents IS NULL OR billed_cents >= 0), "
            "billing_status TEXT NOT NULL DEFAULT 'not_billed' "
            "CHECK (billing_status IN ('not_billed', 'pending_invoice')), "
            "rescheduled_from_id INTEGER REFERENCES visits (id), "
            "cancellation_reason TEXT, " + _META + ", CHECK (ends_at > scheduled_at), "
            "CHECK ((billing_status = 'pending_invoice' AND billed_cents IS NOT NULL "
            "AND bill_owner_id IS NOT NULL AND bill_requested = 1) "
            "OR (billing_status = 'not_billed' AND billed_cents IS NULL))",
            "CREATE INDEX idx_visits_horse ON visits (horse_id, status, scheduled_at)",
            "CREATE INDEX idx_visits_pro ON visits (professional_id, status, scheduled_at)",
            "CREATE INDEX idx_visits_due ON visits (next_due_on, status)",
        ),
    ),
    (
        42,
        "health_events",
        _table(
            "health_events",
            "id INTEGER PRIMARY KEY, "
            "horse_id INTEGER NOT NULL CHECK (horse_id > 0), "
            "visit_id INTEGER REFERENCES visits (id), at TEXT NOT NULL, "
            "kind TEXT NOT NULL "
            "CHECK (kind IN ('illness', 'injury', 'treatment', 'observation')), "
            "detail TEXT NOT NULL, "
            "severity INTEGER NOT NULL CHECK (severity BETWEEN 1 AND 5), " + _META,
            "CREATE INDEX idx_health_events_horse ON health_events (horse_id, at, id)",
            "CREATE INDEX idx_health_events_kind ON health_events (kind, severity, at)",
            "CREATE INDEX idx_health_events_visit ON health_events (visit_id, id)",
        ),
    ),
    (
        43,
        "vaccination_programmes_records",
        _programme_tables(
            "vaccination",
            "vaccine",
            "batch TEXT NOT NULL, given_by TEXT NOT NULL",
        ),
    ),
    (
        44,
        "worming_programmes_records",
        _programme_tables(
            "worming",
            "product",
            "dose_mg INTEGER NOT NULL CHECK (dose_mg > 0), "
            "weight_kg_x10 INTEGER NOT NULL "
            "CHECK (weight_kg_x10 BETWEEN 500 AND 20000)",
        ),
    ),
)
