"""Arena bookings migrations 50-54 (group 9).

Owners and lessons already exist, so bookings carry a real owner
foreign key and migration 51 adds a ``lesson_arena`` link table:
a ``lessons.arena_id`` column would be dropped by the integrity
block's table rebuild at 89, whose checksum is already shipped.
``arena_bookings.series_id`` stays a
plain integer because series land in migration 53, after bookings
in 51; the service validates it inside the booking transaction.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table

ARENA_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        50,
        "arenas",
        _table(
            "arenas",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL UNIQUE, "
            "surface TEXT NOT NULL CHECK (surface IN "
            "('sand', 'grass', 'woodchip', 'all_weather')), "
            "indoor INTEGER NOT NULL CHECK (indoor IN (0, 1)), "
            "capacity_horses INTEGER NOT NULL "
            "CHECK (capacity_horses BETWEEN 1 AND 100), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'maintenance', 'retired')), " + _META,
            "CREATE INDEX idx_arenas_status ON arenas (status, name)",
            "CREATE INDEX idx_arenas_surface ON arenas (surface, indoor, name)",
        ),
    ),
    Migration(
        51,
        "arena_bookings",
        (
            *_table(
                "arena_bookings",
                "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
                "arena_id INTEGER NOT NULL REFERENCES arenas (id), "
                "owner_id INTEGER NOT NULL REFERENCES owners (id), "
                "series_id INTEGER CHECK (series_id IS NULL OR series_id > 0), "
                "starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, "
                "duration_min INTEGER NOT NULL "
                "CHECK (duration_min BETWEEN 15 AND 720), "
                "purpose TEXT NOT NULL CHECK (purpose IN "
                "('lesson', 'schooling', 'clinic', 'event')), "
                "riders_count INTEGER NOT NULL "
                "CHECK (riders_count BETWEEN 1 AND 200), "
                "status TEXT NOT NULL DEFAULT 'held' CHECK (status IN "
                "('held', 'confirmed', 'completed', 'cancelled', 'expired')), "
                "hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), "
                "fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0), "
                "tax_bp INTEGER NOT NULL CHECK (tax_bp BETWEEN 0 AND 10000), "
                "tax_cents INTEGER NOT NULL CHECK (tax_cents >= 0), "
                "hold_expires_at TEXT, cancel_reason TEXT, notes TEXT, " + _META + ", "
                "CHECK (ends_at > starts_at), "
                "CHECK ((status = 'held') = (hold_expires_at IS NOT NULL))",
                "CREATE INDEX idx_arena_bookings_arena "
                "ON arena_bookings (arena_id, starts_at, ends_at)",
                "CREATE INDEX idx_arena_bookings_owner ON arena_bookings (owner_id, starts_at)",
                "CREATE INDEX idx_arena_bookings_status ON arena_bookings (status, starts_at)",
                "CREATE INDEX idx_arena_bookings_series ON arena_bookings (series_id, starts_at)",
            ),
            *_table(
                "lesson_arena",
                "lesson_id INTEGER PRIMARY KEY REFERENCES lessons (id), "
                "arena_id INTEGER NOT NULL REFERENCES arenas (id), " + _META,
                "CREATE INDEX idx_lesson_arena_arena ON lesson_arena (arena_id, lesson_id)",
            ),
        ),
    ),
    Migration(
        52,
        "arena_blocks",
        _table(
            "arena_blocks",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "arena_id INTEGER NOT NULL REFERENCES arenas (id), "
            "starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, "
            "duration_min INTEGER NOT NULL "
            "CHECK (duration_min BETWEEN 15 AND 10080), "
            "kind TEXT NOT NULL CHECK (kind IN ('maintenance', 'event', 'closure')), "
            "reason TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'cancelled')), "
            "cancel_reason TEXT, " + _META + ", CHECK (ends_at > starts_at)",
            "CREATE INDEX idx_arena_blocks_arena ON arena_blocks (arena_id, starts_at, ends_at)",
            "CREATE INDEX idx_arena_blocks_status ON arena_blocks (status, starts_at)",
        ),
    ),
    Migration(
        53,
        "booking_series",
        _table(
            "booking_series",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "arena_id INTEGER NOT NULL REFERENCES arenas (id), "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "purpose TEXT NOT NULL CHECK (purpose IN "
            "('lesson', 'schooling', 'clinic', 'event')), "
            "weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6), "
            "start_time TEXT NOT NULL CHECK (length(start_time) = 5), "
            "duration_min INTEGER NOT NULL "
            "CHECK (duration_min BETWEEN 15 AND 720), "
            "from_date TEXT NOT NULL, to_date TEXT NOT NULL, "
            "riders_count INTEGER NOT NULL "
            "CHECK (riders_count BETWEEN 1 AND 200), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'cancelled')), "
            "cancel_reason TEXT, notes TEXT, " + _META + ", "
            "CHECK (to_date >= from_date)",
            "CREATE INDEX idx_booking_series_arena ON booking_series (arena_id, status, from_date)",
            "CREATE INDEX idx_booking_series_owner ON booking_series (owner_id, status, from_date)",
        ),
    ),
    Migration(
        54,
        "arena_rates",
        _table(
            "arena_rates",
            "id INTEGER PRIMARY KEY, "
            "arena_id INTEGER NOT NULL REFERENCES arenas (id), "
            "purpose TEXT NOT NULL CHECK (purpose IN "
            "('lesson', 'schooling', 'clinic', 'event')), "
            "hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), "
            "tax_bp INTEGER NOT NULL CHECK (tax_bp BETWEEN 0 AND 10000), "
            + _META
            + ", UNIQUE (arena_id, purpose)",
            "CREATE INDEX idx_arena_rates_purpose ON arena_rates (purpose, arena_id)",
        ),
    ),
)
