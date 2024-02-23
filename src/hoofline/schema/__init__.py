"""Numbered, forward-only schema migrations.

Migrations are grouped in blocks of five per domain area. The
foundation block is 1-9 (users, audit, settings); domain blocks start
at 10 and step by five so a new area never renumbers an old one. A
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
