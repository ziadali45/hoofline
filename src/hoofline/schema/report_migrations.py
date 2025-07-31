"""Reports & analytics migrations 90-94 (group 16).

Saved definitions name a report kind plus validated JSON params;
runs snapshot one execution (period, as-of date, result JSON, row
count, USD-cent total) so a printed report never drifts when the
underlying yard data moves on. KPI snapshots store numerator and
denominator beside every basis-point value -- never a bare percent.
Run rows persist the grouped breakdown, and ageing entries persist
the per-invoice buckets behind an ageing run. Money is integer USD
cents; percentages are integer basis points.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table

_KINDS = (
    "'occupancy', 'revenue', 'ageing', 'lessons', 'feed_cost', "
    "'health', 'staff', 'summary'"
)

REPORT_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        90,
        "report_definitions",
        _table(
            "report_definitions",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            f"kind TEXT NOT NULL CHECK (kind IN ({_KINDS})), "
            "description TEXT, "
            "params_json TEXT NOT NULL DEFAULT '{}' "
            "CHECK (json_valid(params_json)), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'archived')), " + _META,
            "CREATE INDEX idx_report_defs_kind ON report_definitions "
            "(kind, status, code)",
            "CREATE INDEX idx_report_defs_status ON report_definitions "
            "(status, code)",
        ),
    ),
    Migration(
        91,
        "report_runs",
        _table(
            "report_runs",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "definition_id INTEGER NOT NULL "
            "REFERENCES report_definitions (id), "
            f"kind TEXT NOT NULL CHECK (kind IN ({_KINDS})), "
            "period_start TEXT NOT NULL, period_end TEXT NOT NULL, "
            "as_of TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'completed' "
            "CHECK (status IN ('completed', 'failed')), "
            "started_at TEXT NOT NULL, finished_at TEXT NOT NULL, "
            "row_count INTEGER NOT NULL DEFAULT 0 "
            "CHECK (row_count >= 0), "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "result_json TEXT NOT NULL DEFAULT '{}' "
            "CHECK (json_valid(result_json)), "
            "error_detail TEXT, " + _META
            + ", CHECK (period_end > period_start), "
            "CHECK (finished_at >= started_at), "
            "CHECK ((status = 'failed') = (error_detail IS NOT NULL))",
            "CREATE INDEX idx_report_runs_definition ON report_runs "
            "(definition_id, started_at)",
            "CREATE INDEX idx_report_runs_kind ON report_runs "
            "(kind, as_of, status)",
            "CREATE INDEX idx_report_runs_status ON report_runs "
            "(status, started_at)",
        ),
    ),
)
