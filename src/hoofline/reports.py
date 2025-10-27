"""Reports & analytics: public facade over the report modules.

Saved definitions (:mod:`hoofline.report_definitions`), live
analytics (:mod:`hoofline.report_analytics`, ``report_ageing``,
``report_ops``), dispatch/summary (:mod:`hoofline.report_compute`),
runs and KPI snapshots (:mod:`hoofline.report_runs`,
``report_execute``), health/metrics (:mod:`hoofline.report_metrics`).
See ``docs/reports.md``.
"""

from __future__ import annotations

from hoofline.report_ageing import ageing, bucket_for
from hoofline.report_analytics import lessons, occupancy, revenue
from hoofline.report_common import (
    BUCKETS,
    GROUPINGS,
    KINDS,
    RUN_STATUSES,
    STATUSES,
    bp,
    clean_params,
    period,
)
from hoofline.report_compute import compute
from hoofline.report_definitions import (
    get_definition,
    list_definitions,
    set_definition,
    set_definition_status,
)
from hoofline.report_execute import run_definition
from hoofline.report_metrics import report_health, report_metrics, report_tables_present
from hoofline.report_ops import feed_cost, health_compliance, staff_hours
from hoofline.report_runs import (
    get_kpi,
    get_run,
    list_kpis,
    list_runs,
    snapshot_kpis,
)

__all__ = [
    "BUCKETS", "GROUPINGS", "KINDS", "RUN_STATUSES", "STATUSES", "ageing", "bp",
    "bucket_for", "clean_params", "compute", "feed_cost", "get_definition",
    "get_kpi", "get_run", "health_compliance", "lessons", "list_definitions",
    "list_kpis", "list_runs", "occupancy", "period", "report_health", "report_metrics",
    "report_tables_present", "revenue", "run_definition", "set_definition",
    "set_definition_status", "snapshot_kpis", "staff_hours",
]
