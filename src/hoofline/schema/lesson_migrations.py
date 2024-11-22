"""Lessons & instructors migrations 45-49 (group 8).

Owners/horses tables already exist, so riders/packages carry real
foreign keys; lessons.package_id is a plain integer because
packages land in migration 49, after lessons (47). The service
validates it in-transaction.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table

LESSON_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        45,
        "instructors",
        _table(
            "instructors",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "qualifications TEXT, "
            "hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'inactive')), " + _META,
            "CREATE INDEX idx_instructors_status ON instructors (status, name)",
        ),
    ),
    Migration(
        46,
        "lesson_types",
        _table(
            "lesson_types",
            "id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "duration_min INTEGER NOT NULL CHECK (duration_min BETWEEN 5 AND 480), "
            "price_cents INTEGER NOT NULL CHECK (price_cents >= 0), "
            "max_riders INTEGER NOT NULL CHECK (max_riders BETWEEN 1 AND 50), "
            "tax_bp INTEGER NOT NULL CHECK (tax_bp BETWEEN 0 AND 10000), " + _META,
            "CREATE INDEX idx_lesson_types_name ON lesson_types (name, code)",
        ),
    ),
    Migration(
        47,
        "lessons",
        _table(
            "lessons",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "type_id INTEGER NOT NULL REFERENCES lesson_types (id), "
            "instructor_id INTEGER NOT NULL REFERENCES instructors (id), "
            "horse_id INTEGER REFERENCES horses (id), "
            "package_id INTEGER CHECK (package_id IS NULL OR package_id > 0), "
            "starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, "
            "duration_min INTEGER NOT NULL CHECK (duration_min BETWEEN 5 AND 480), "
            "status TEXT NOT NULL DEFAULT 'booked' "
            "CHECK (status IN ('booked', 'completed', 'cancelled', 'no_show')), "
            "price_cents INTEGER NOT NULL CHECK (price_cents >= 0), "
            "tax_bp INTEGER NOT NULL CHECK (tax_bp BETWEEN 0 AND 10000), "
            "tax_cents INTEGER NOT NULL CHECK (tax_cents >= 0), "
            "instructor_hourly_cents INTEGER NOT NULL "
            "CHECK (instructor_hourly_cents >= 0), "
            "credit_state TEXT NOT NULL DEFAULT 'none' CHECK (credit_state IN "
            "('none', 'reserved', 'consumed', 'refunded', 'forfeited')), "
            "notes TEXT, cancel_reason TEXT, " + _META + ", "
            "CHECK (ends_at > starts_at), "
            "CHECK ((package_id IS NULL) = (credit_state = 'none'))",
            "CREATE INDEX idx_lessons_instructor ON lessons (instructor_id, starts_at, ends_at)",
            "CREATE INDEX idx_lessons_horse ON lessons (horse_id, starts_at, ends_at)",
            "CREATE INDEX idx_lessons_status ON lessons (status, starts_at)",
            "CREATE INDEX idx_lessons_package ON lessons (package_id, status)",
        ),
    ),
    Migration(
        48,
        "lesson_riders",
        _table(
            "lesson_riders",
            "id INTEGER PRIMARY KEY, "
            "lesson_id INTEGER NOT NULL REFERENCES lessons (id), "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "rider_name TEXT NOT NULL, "
            "horse_id INTEGER REFERENCES horses (id), " + _META + ", "
            "UNIQUE (lesson_id, owner_id, rider_name)",
            "CREATE INDEX idx_riders_lesson ON lesson_riders (lesson_id, id)",
            "CREATE INDEX idx_riders_owner ON lesson_riders (owner_id, lesson_id)",
            "CREATE INDEX idx_riders_horse ON lesson_riders (horse_id, lesson_id)",
        ),
    ),
    Migration(
        49,
        "lesson_packages",
        _table(
            "lesson_packages",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "type_id INTEGER NOT NULL REFERENCES lesson_types (id), "
            "credits_total INTEGER NOT NULL CHECK (credits_total BETWEEN 1 AND 1000), "
            "credits_used INTEGER NOT NULL DEFAULT 0 "
            "CHECK (credits_used BETWEEN 0 AND credits_total), "
            "expires_on TEXT NOT NULL, "
            "price_cents INTEGER NOT NULL CHECK (price_cents >= 0), " + _META,
            "CREATE INDEX idx_packages_owner ON lesson_packages (owner_id, expires_on)",
            "CREATE INDEX idx_packages_type ON lesson_packages (type_id, expires_on)",
        ),
    ),
)
