"""Numbered, forward-only schema migrations.

Migrations are grouped in blocks of five per domain area
(foundation 1-9, owners 10-14, horses 15-19, yard 20-24, livery
25-29, billing 30-34, feed 35-39, health 40-44, lessons 45-49,
arena 50-54, rotas 55-59, transport 60-64, competitions 65-69,
tack 70-74, notifications 75-79, access/reports/DQ/audit 80-84
in ``access_migrations``), stepping by five so a new area never
renumbers an old one. The integrity block 85-89 (in
``integrity_migrations``) adds foreign keys for references that
shipped as plain integers while blocks were built in parallel,
reports/analytics are 90-94 (in ``report_migrations``), the owner
portal is 95-99 (in ``portal_migrations``), portability is
100-104 (in ``portability_migrations``), facilities are
105-109 (in ``facility_migrations``), breeding/foaling are
110-114 (in ``breeding_migrations``), horse insurance is
115-119 (in ``insurance_migrations``), and farrier/shoeing/dental
are 120-124 (in ``farrier_migrations``), the highest block.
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
