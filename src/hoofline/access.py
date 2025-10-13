"""Access, reports, data quality, audit: public facade (80-84).

Implementation lives in :mod:`hoofline.access_users`,
:mod:`hoofline.access_permissions`, :mod:`hoofline.access_guard`,
:mod:`hoofline.reports`, :mod:`hoofline.reports_ops`,
:mod:`hoofline.report_snapshots`, :mod:`hoofline.dq`, and
:mod:`hoofline.audit_queries`; see ``docs/access-reports.md``.
"""

from __future__ import annotations

from hoofline.access_common import PERMISSIONS, READ_PERMISSIONS, ROLES, SEED_MATRIX
from hoofline.access_guard import permission_for
from hoofline.access_permissions import (
    check_permission,
    grant_permission,
    list_permissions,
    require_permission,
    revoke_permission,
    seed_permissions,
)
from hoofline.access_users import add_user, get_user, list_users, set_user_active, set_user_role
from hoofline.audit_queries import (
    export_audit,
    get_audit_entry,
    list_audit,
    verify_audit,
    verify_export,
)
from hoofline.dq import get_issue, list_issues, run_dq, transition_issue
from hoofline.report_snapshots import get_snapshot, list_snapshots, save_snapshot
from hoofline.reports import arrears_report, occupancy_report, revenue_report
from hoofline.reports_ops import feed_cost_report, health_report_kpi, lessons_report, staff_report

__all__ = [
    "PERMISSIONS", "READ_PERMISSIONS", "ROLES", "SEED_MATRIX",
    "add_user", "arrears_report", "check_permission", "export_audit",
    "feed_cost_report", "get_audit_entry", "get_issue", "get_snapshot",
    "get_user", "grant_permission", "health_report_kpi", "lessons_report",
    "list_audit", "list_issues", "list_permissions", "list_snapshots",
    "list_users", "occupancy_report", "permission_for", "require_permission",
    "revenue_report", "revoke_permission", "run_dq", "save_snapshot",
    "seed_permissions", "set_user_active", "set_user_role", "staff_report",
    "transition_issue", "verify_audit", "verify_export",
]  # fmt: skip
