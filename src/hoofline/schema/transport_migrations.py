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
            *_table(
                "booking_horses",
                "booking_id INTEGER NOT NULL REFERENCES transport_bookings (id), "
                "horse_id INTEGER NOT NULL REFERENCES horses (id), "
                "added_at TEXT NOT NULL, added_by TEXT NOT NULL, "
                "PRIMARY KEY (booking_id, horse_id)",
                "CREATE INDEX idx_booking_horses_horse ON booking_horses "
                "(horse_id, booking_id)",
            ),
        ),
    ),
    Migration(
        62,
        "hire_boxes",
        (
            *_table(
                "hire_boxes",
                "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
                "name TEXT NOT NULL UNIQUE, "
                "capacity_horses INTEGER NOT NULL "
                "CHECK (capacity_horses BETWEEN 1 AND 4), "
                "daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0), "
                "status TEXT NOT NULL DEFAULT 'available' "
                "CHECK (status IN ('available', 'maintenance', 'retired')), "
                + _META,
                "CREATE INDEX idx_hire_boxes_status ON hire_boxes (status, name)",
            ),
            *_table(
                "transport_booking_boxes",
                "booking_id INTEGER NOT NULL REFERENCES transport_bookings (id), "
                "hire_box_id INTEGER NOT NULL REFERENCES hire_boxes (id), "
                "daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0), "
                "added_at TEXT NOT NULL, added_by TEXT NOT NULL, "
                "PRIMARY KEY (booking_id, hire_box_id)",
                "CREATE INDEX idx_booking_boxes_box ON transport_booking_boxes "
                "(hire_box_id, booking_id)",
            ),
        ),
    ),
    Migration(
        63,
        "journey_legs",
        _table(
            "journey_legs",
            "id INTEGER PRIMARY KEY, "
            "booking_id INTEGER NOT NULL REFERENCES transport_bookings (id), "
            "seq INTEGER NOT NULL CHECK (seq >= 1), "
            "from_place TEXT NOT NULL, to_place TEXT NOT NULL, "
            "distance_km_x10 INTEGER NOT NULL "
            "CHECK (distance_km_x10 BETWEEN 1 AND 100000), "
            "depart_at TEXT NOT NULL, arrive_at TEXT NOT NULL, " + _META + ", "
            "UNIQUE (booking_id, seq), CHECK (arrive_at > depart_at)",
            "CREATE INDEX idx_legs_booking ON journey_legs (booking_id, seq)",
        ),
    ),
    Migration(
        64,
        "transport_charges",
        _table(
            "transport_charges",
            "id INTEGER PRIMARY KEY, "
            "booking_id INTEGER NOT NULL REFERENCES transport_bookings (id), "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "code TEXT NOT NULL "
            "CHECK (code IN ('share', 'cancellation_fee', 'no_show_fee')), "
            "amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0), "
            "bp INTEGER CHECK (bp IS NULL OR bp BETWEEN 0 AND 10000), "
            + _META
            + ", UNIQUE (booking_id, owner_id, code)",
            "CREATE INDEX idx_transport_charges_booking ON transport_charges "
            "(booking_id, code)",
            "CREATE INDEX idx_transport_charges_owner ON transport_charges "
            "(owner_id, booking_id)",
        ),
    ),
)
