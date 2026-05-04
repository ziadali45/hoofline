"""Arena migrations 50-54 upgrade a pre-arena database in place."""

from __future__ import annotations

from hoofline.schema import apply_migrations, current_version
from hoofline.store import Store


def test_arena_block_applies_after_integrity(yard_store: Store) -> None:
    # Simulate a database migrated to 124 before the arena block
    # existed: drop the arena tables and their registry rows.
    with yard_store.transaction() as conn:
        for table in (
            "arena_rates",
            "booking_series",
            "arena_blocks",
            "lesson_arena",
            "arena_bookings",
            "arenas",
        ):
            conn.execute(f"DROP TABLE {table}")
        conn.execute("DELETE FROM schema_migrations WHERE version BETWEEN 50 AND 54")
    assert current_version(yard_store) == 124
    assert apply_migrations(yard_store) == [50, 51, 52, 53, 54]
    assert current_version(yard_store) == 124
    assert apply_migrations(yard_store) == []
    tables = {
        row["name"] for row in yard_store.query("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"arenas", "arena_bookings", "lesson_arena"} <= tables
