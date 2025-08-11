"""Access/report/DQ/audit metrics and health invariants (80-84).

A broken audit chain or a yard with users but no active owner is
a health error; open data-quality issues are a warning with the
count. Counters feed ``hoofline metrics`` under the ``access``
group. Money counters stay USD cents.
"""

from __future__ import annotations

from hoofline.access_common import total
from hoofline.audit_queries import verify_audit
from hoofline.store import Store


def access_tables_present(store: Store) -> bool:
    row = store.query_one(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'permissions'"
    )
    return row is not None


def _by(store: Store, table: str, column: str) -> dict[str, int]:
    rows = store.query(f"SELECT {column} AS key, COUNT(*) AS n FROM {table} GROUP BY {column}")
    return {str(row["key"]): int(str(row["n"])) for row in rows}


def access_metrics(store: Store) -> dict[str, object]:
    if not access_tables_present(store):
        return {"users_total": 0, "open_dq_issues": 0, "audit_chain_ok": 0}
    verdict = verify_audit(store)
    return {
        "users_total": total(store, "users"),
        "users_active": total(store, "users WHERE is_active = 1"),
        "users_by_role": _by(store, "users WHERE is_active = 1", "role"),
        "permissions_total": total(store, "permissions"),
        "role_grants_total": total(store, "role_permissions"),
        "report_snapshots_total": total(store, "report_snapshots"),
        "dq_issues_by_status": _by(store, "data_quality_issues", "status"),
        "open_dq_issues": total(
            store, "data_quality_issues WHERE status IN ('open', 'acknowledged')"
        ),
        "audit_entries_total": verdict["entries"],
        "audit_chain_ok": 1 if verdict["ok"] else 0,
        "audit_exports_total": total(store, "audit_exports"),
        "auth_denied_total": total(store, "audit_log WHERE action = 'auth.denied'"),
    }


def access_health(store: Store) -> dict[str, object]:
    if not access_tables_present(store):
        return {"status": "warn", "detail": "access tables missing; run init"}
    metrics = access_metrics(store)
    if not metrics["audit_chain_ok"]:
        return {"status": "error", "detail": "audit hash chain is broken"}
    owners = metrics["users_by_role"]
    if metrics["users_total"] and isinstance(owners, dict) and not owners.get("owner"):
        return {"status": "error", "detail": "users exist but no active owner"}
    if metrics["open_dq_issues"]:
        return {"status": "warn",
                "detail": f"{metrics['open_dq_issues']} open data-quality issues"}  # fmt: skip
    return {"status": "ok",
            "detail": f"{metrics['users_active']} active users, audit chain ok, "
                      f"{metrics['report_snapshots_total']} snapshots"}  # fmt: skip

