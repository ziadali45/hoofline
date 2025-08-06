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
    Migration(
        92,
        "kpi_snapshots",
        _table(
            "kpi_snapshots",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "run_id INTEGER REFERENCES report_runs (id), "
            "metric TEXT NOT NULL, "
            "period_start TEXT NOT NULL, period_end TEXT NOT NULL, "
            "as_of TEXT NOT NULL, "
            "numerator INTEGER NOT NULL, "
            "denominator INTEGER NOT NULL CHECK (denominator >= 0), "
            "value_bp INTEGER, value_cents INTEGER, "
            "unit TEXT NOT NULL CHECK (unit IN "
            "('bp', 'cents', 'count', 'minutes', 'cents_per_day')), "
            + _META
            + ", CHECK (period_end > period_start), "
            "CHECK (unit != 'bp' OR value_bp IS NOT NULL "
            "OR denominator = 0)",
            "CREATE UNIQUE INDEX idx_kpi_run_metric ON kpi_snapshots "
            "(run_id, metric) WHERE run_id IS NOT NULL",
            "CREATE INDEX idx_kpi_metric_asof ON kpi_snapshots "
            "(metric, as_of, id)",
            "CREATE INDEX idx_kpi_run ON kpi_snapshots (run_id, metric)",
        ),
    ),
    Migration(
        93,
        "report_run_rows",
        _table(
            "report_run_rows",
            "id INTEGER PRIMARY KEY, "
            "run_id INTEGER NOT NULL REFERENCES report_runs (id), "
            "seq INTEGER NOT NULL CHECK (seq >= 1), "
            "group_key TEXT NOT NULL, label TEXT NOT NULL, "
            "count_value INTEGER NOT NULL DEFAULT 0 "
            "CHECK (count_value >= 0), "
            "amount_cents INTEGER NOT NULL DEFAULT 0, "
            "numerator INTEGER, "
            "denominator INTEGER CHECK (denominator IS NULL "
            "OR denominator >= 0), "
            "value_bp INTEGER, "
            "detail_json TEXT NOT NULL DEFAULT '{}' "
            "CHECK (json_valid(detail_json)), " + _META
            + ", UNIQUE (run_id, seq), UNIQUE (run_id, group_key)",
            "CREATE INDEX idx_report_rows_run ON report_run_rows "
            "(run_id, seq)",
            "CREATE INDEX idx_report_rows_group ON report_run_rows "
            "(group_key, run_id)",
        ),
    ),
    Migration(
        94,
        "report_ageing_entries",
        _table(
            "report_ageing_entries",
            "id INTEGER PRIMARY KEY, "
            "run_id INTEGER NOT NULL REFERENCES report_runs (id), "
            "invoice_id INTEGER NOT NULL REFERENCES invoices (id), "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "bucket TEXT NOT NULL CHECK (bucket IN "
            "('not_due', 'days_0_30', 'days_31_60', 'days_61_90', "
            "'days_90_plus')), "
            "due_on TEXT NOT NULL, days_overdue INTEGER NOT NULL, "
            "balance_cents INTEGER NOT NULL CHECK (balance_cents > 0), "
            + _META
            + ", UNIQUE (run_id, invoice_id)",
            "CREATE INDEX idx_ageing_run_bucket "
            "ON report_ageing_entries (run_id, bucket)",
            "CREATE INDEX idx_ageing_owner_bucket "
            "ON report_ageing_entries (owner_id, bucket, run_id)",
            "CREATE INDEX idx_ageing_invoice "
            "ON report_ageing_entries (invoice_id, run_id)",
        ),
    ),
)
