"""Arena bookings migrations 50-54 (group 9).

Owners and lessons already exist, so bookings carry a real owner
foreign key and migration 51 adds the nullable ``lessons.arena_id``
link the overlap rules need. ``arena_bookings.series_id`` stays a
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
)
