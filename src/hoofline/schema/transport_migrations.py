"""Transport & box hire migrations 60-64 (group 11).

Owners, horses, and users already exist on this base, so bookings
carry real foreign keys from the start. Money is integer USD cents
snapshotted onto the booking (``base_cents``/``per_km_cents`` from
the vehicle, ``daily_cents`` from each hire box at attach time via
the booking-box row), so later rate changes never rewrite a booked
journey. Distances are integer tenths of a kilometre
(``distance_km_x10``); no float ever touches mileage or money.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table

TRANSPORT_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        60,
        "vehicles",
        _table(
            "vehicles",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "kind TEXT NOT NULL CHECK (kind IN ('lorry', 'trailer')), "
            "capacity_horses INTEGER NOT NULL "
            "CHECK (capacity_horses BETWEEN 1 AND 20), "
            "plate TEXT NOT NULL UNIQUE, "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'maintenance', 'retired')), "
            "base_cents INTEGER NOT NULL CHECK (base_cents >= 0), "
            "per_km_cents INTEGER NOT NULL CHECK (per_km_cents >= 0), " + _META,
            "CREATE INDEX idx_vehicles_status ON vehicles (status, kind, name)",
            "CREATE INDEX idx_vehicles_plate ON vehicles (plate)",
        ),
    ),
    Migration(
        61,
        "transport_bookings",
        (
            *_table(
                "transport_bookings",
                "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
                "vehicle_id INTEGER NOT NULL REFERENCES vehicles (id), "
                "owner_id INTEGER NOT NULL REFERENCES owners (id), "
                "driver_user_id INTEGER REFERENCES users (id), "
                "external_driver TEXT, "
                "starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, "
                "purpose TEXT NOT NULL "
                "CHECK (purpose IN ('show', 'vet', 'move', 'hire')), "
                "status TEXT NOT NULL DEFAULT 'requested' "
                "CHECK (status IN ('requested', 'confirmed', 'in_transit', "
                "'completed', 'cancelled', 'no_show')), "
                "base_cents INTEGER NOT NULL CHECK (base_cents >= 0), "
                "per_km_cents INTEGER NOT NULL CHECK (per_km_cents >= 0), "
                "cancel_reason TEXT, cancelled_at TEXT, "
                "fee_bp INTEGER CHECK (fee_bp IS NULL OR fee_bp BETWEEN 0 AND 10000), "
                + _META
                + ", CHECK (ends_at > starts_at), "
                "CHECK ((driver_user_id IS NULL) != (external_driver IS NULL))",
                "CREATE INDEX idx_transport_vehicle ON transport_bookings "
                "(vehicle_id, starts_at, ends_at)",
                "CREATE INDEX idx_transport_owner ON transport_bookings "
                "(owner_id, starts_at)",
                "CREATE INDEX idx_transport_status ON transport_bookings "
                "(status, starts_at)",
            ),
