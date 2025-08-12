"""Numbered, forward-only schema migrations.

Migrations are grouped in blocks of five per domain area. The
foundation block is 1-9 (users, audit, settings); owners are 10-14,
horses 15-19, yard 20-24, livery 25-29, pricing/billing 30-34,
feed stock 35-39, health 40-44, lessons 45-49, arena 50-54,
rotas 55-59, transport 60-64, competitions 65-69, tack 70-74,
notifications 75-79, integrity foreign keys 85-89, and facilities
105-109; blocks step by five so a new area never renumbers an old
one. ``SCHEMA_VERSION`` is the latest migration. A shipped
migration is immutable: its checksum is stored when applied and
verified on every later run.
"""

from hoofline.schema.migrations import (
    MIGRATIONS,
    SCHEMA_VERSION,
    Migration,
    apply_migrations,
    current_version,
)

__all__ = ["MIGRATIONS", "SCHEMA_VERSION", "Migration", "apply_migrations", "current_version"]
