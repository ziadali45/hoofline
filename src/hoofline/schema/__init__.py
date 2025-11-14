"""Numbered, forward-only schema migrations.

Migrations are grouped in blocks of five per domain area. The
foundation block is 1-9 (users, audit, settings); owners are 10-14,
horses 15-19, yard 20-24, livery 25-29, pricing/billing 30-34,
feed stock 35-39, health 40-44, lessons 45-49 (in
``lesson_migrations``), arena bookings 50-54 (in
``arena_migrations``), and later domain blocks step by five so a
new area never renumbers an old one. The integrity block 85-89 (in
``integrity_migrations``) adds foreign keys for references that
shipped as plain integers while blocks were built in parallel,
and portability is 100-104 (in ``portability_migrations``);
80-99 stay reserved for parallel blocks.
``SCHEMA_VERSION`` is the latest migration. A
shipped migration is immutable: its checksum is stored when applied
and verified on every later run.
"""

from hoofline.schema.migrations import (
    MIGRATIONS,
    SCHEMA_VERSION,
    Migration,
    apply_migrations,
    current_version,
)

__all__ = ["MIGRATIONS", "SCHEMA_VERSION", "Migration", "apply_migrations", "current_version"]
