"""Access, reports, data quality, audit schema block, migrations 80-84.

Roles live on the foundation ``users`` table (migration 1); this
block adds the permission catalog and role grants (80-81), saved
report snapshots (82), data-quality issues (83), and audit export
records (84). Money in snapshots stays integer USD cents inside
``payload_json``; KPI ratios are integer basis points. See
``docs/access-reports.md``.
"""

from __future__ import annotations

from hoofline.schema.base import META, Migration, table

_ROLES = "'owner', 'manager', 'staff', 'instructor', 'viewer'"

ACCESS_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        80,
        "permissions",
        table(
            "permissions",
            "id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, "
            "domain TEXT NOT NULL, action TEXT NOT NULL, "
            "description TEXT NOT NULL, " + META + ", "
            "CHECK (code = domain || '.' || action)",
            "CREATE INDEX idx_permissions_domain ON permissions (domain, action)",
        ),
    ),
    Migration(
        81,
        "role_permissions",
        table(
            "role_permissions",
            f"role TEXT NOT NULL CHECK (role IN ({_ROLES})), "
            "permission_code TEXT NOT NULL REFERENCES permissions (code), "
            "granted_by TEXT NOT NULL, granted_at TEXT NOT NULL, "
            "PRIMARY KEY (role, permission_code)",
            "CREATE INDEX idx_role_permissions_code "
            "ON role_permissions (permission_code, role)",
        ),
    ),
)
