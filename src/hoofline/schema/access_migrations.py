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
            "CREATE INDEX idx_role_permissions_code ON role_permissions (permission_code, role)",
        ),
    ),
    Migration(
        82,
        "report_snapshots",
        table(
            "report_snapshots",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "kind TEXT NOT NULL CHECK (kind IN ('occupancy', 'revenue', 'arrears', "
            "'lessons', 'feed_cost', 'health', 'staff')), "
            "period_start TEXT NOT NULL, period_end TEXT NOT NULL, "
            "numerator INTEGER NOT NULL, denominator INTEGER NOT NULL "
            "CHECK (denominator >= 0), value_bp INTEGER, "
            "payload_json TEXT NOT NULL, " + META + ", "
            "CHECK (period_end >= period_start)",
            "CREATE INDEX idx_snapshots_kind ON report_snapshots (kind, period_start)",
        ),
    ),
    Migration(
        83,
        "data_quality_issues",
        table(
            "data_quality_issues",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "check_code TEXT NOT NULL, entity_type TEXT NOT NULL, "
            "entity_id TEXT NOT NULL, detail TEXT NOT NULL, "
            "severity TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high')), "
            "status TEXT NOT NULL DEFAULT 'open' CHECK (status IN "
            "('open', 'acknowledged', 'resolved', 'wontfix')), "
            "dedupe_key TEXT NOT NULL UNIQUE, first_seen_at TEXT NOT NULL, "
            "last_seen_at TEXT NOT NULL, seen_count INTEGER NOT NULL DEFAULT 1 "
            "CHECK (seen_count >= 1), resolution_note TEXT, resolved_by TEXT, "
            "resolved_at TEXT, " + META,
            "CREATE INDEX idx_dq_status ON data_quality_issues (status, severity, id)",
            "CREATE INDEX idx_dq_check ON data_quality_issues (check_code, status)",
        ),
    ),
    Migration(
        84,
        "audit_exports",
        table(
            "audit_exports",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "actor TEXT NOT NULL, filter_json TEXT NOT NULL DEFAULT '{}', "
            "row_count INTEGER NOT NULL CHECK (row_count >= 0), "
            "first_entry_id INTEGER, last_entry_id INTEGER, "
            "chain_head_hash TEXT NOT NULL, " + META + ", "
            "CHECK ((first_entry_id IS NULL) = (last_entry_id IS NULL)), "
            "CHECK (last_entry_id IS NULL OR last_entry_id >= first_entry_id)",
            "CREATE INDEX idx_audit_exports_actor ON audit_exports (actor, id)",
        ),
    ),
)
