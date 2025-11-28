"""Dispatch for user/perm/dq/audit CLI commands.

``handle_legacy_report`` serves the access-block KPI commands
inside the unified ``report`` tree (see ``reports_handlers``).
"""

from __future__ import annotations

import argparse

from hoofline.access_permissions import (
    check_permission,
    grant_permission,
    list_permissions,
    revoke_permission,
    seed_permissions,
)
from hoofline.access_users import add_user, get_user, list_users, set_user_active, set_user_role
from hoofline.audit_queries import export_audit, get_audit_entry, list_audit, verify_audit
from hoofline.cli_common import page_from_args, result, today_from_args
from hoofline.config import from_env
from hoofline.dq import get_issue, list_issues, run_dq, transition_issue
from hoofline.errors import ValidationError
from hoofline.observability import configure_runtime
from hoofline.report_snapshots import get_snapshot, list_snapshots, save_snapshot
from hoofline.reports import arrears_report, occupancy_report, revenue_report
from hoofline.reports_ops import feed_cost_report, health_report_kpi, lessons_report, staff_report
from hoofline.schema import apply_migrations
from hoofline.store import Store
from hoofline.validation import require_actor

Result = tuple[dict[str, object], str, int]


def _handle_user(store: Store, args: argparse.Namespace) -> Result:
    command = args.user_command
    if command == "add":
        return result(add_user(store, actor=args.actor, name=args.username,
                               display_name=args.display_name, user_role=args.role))  # fmt: skip
    if command == "list":
        active = None if args.active is None else args.active == "yes"
        return result(list_users(store, page=page_from_args(args), sort=args.sort,
                                 user_role=args.role, active=active))  # fmt: skip
    if command == "show":
        return result(get_user(store, args.username))
    if command == "role":
        return result(set_user_role(store, actor=args.actor, name=args.username,
                                    user_role=args.role))  # fmt: skip
    if command in ("activate", "deactivate"):
        return result(set_user_active(store, actor=args.actor, name=args.username,
                                      active=command == "activate"))  # fmt: skip
    raise ValidationError(f"unknown user command: {command}")


def _handle_perm(store: Store, args: argparse.Namespace) -> Result:
    command = args.perm_command
    if command == "list":
        return result(list_permissions(store, for_role=args.role))
    if command == "check":
        return result(check_permission(store, actor=args.username, code=args.permission))
    if command == "seed":
        return result(seed_permissions(store, actor=args.actor))
    if command in ("grant", "revoke"):
        fn = grant_permission if command == "grant" else revoke_permission
        return result(fn(store, actor=args.actor, for_role=args.role, code=args.permission))
    raise ValidationError(f"unknown perm command: {command}")


_PERIOD_REPORTS = {
    "occupancy": occupancy_report,
    "revenue": revenue_report,
    "lessons": lessons_report,
    "feed-cost": feed_cost_report,
    "staff": staff_report,
}


def handle_legacy_report(store: Store, args: argparse.Namespace) -> Result:
    command = args.report_command
    if command == "snapshots":
        return result(list_snapshots(store, page=page_from_args(args), sort=args.sort,
                                     kind=args.kind))  # fmt: skip
    if command == "snapshot":
        return result(get_snapshot(store, args.ref))
    if command in _PERIOD_REPORTS:
        payload = _PERIOD_REPORTS[command](store, start=args.from_date, end=args.to_date)
        start, end = args.from_date, args.to_date
    elif command == "arrears":
        start = end = today_from_args(args)
        payload = arrears_report(store, today=start)
    elif command == "health":
        start = end = today_from_args(args)
        payload = health_report_kpi(store, today=start)
    else:
        raise ValidationError(f"unknown report command: {command}")
    if args.save:
        actor = require_actor(args.actor or "")
        saved = save_snapshot(store, actor=actor, payload=payload, start=start, end=end)
        payload = {**payload, "snapshot_ref": saved["ref"]}
    return result(payload)


def _handle_dq(store: Store, args: argparse.Namespace) -> Result:
    command = args.dq_command
    if command == "run":
        return result(run_dq(store, actor=args.actor, today=today_from_args(args)))
    if command == "list":
        return result(list_issues(store, page=page_from_args(args), sort=args.sort,
                                  status=args.status, check_code=args.check,
                                  severity=args.severity))  # fmt: skip
    if command == "show":
        return result(get_issue(store, args.ref))
    if command in (targets := {"acknowledge": "acknowledged", "resolve": "resolved",
                               "wontfix": "wontfix"}):  # fmt: skip
        return result(transition_issue(store, actor=args.actor, ref=args.ref,
                                       target=targets[command], note=args.note))  # fmt: skip
    raise ValidationError(f"unknown dq command: {command}")


def _handle_audit(store: Store, args: argparse.Namespace) -> Result:
    command = args.audit_command
    if command == "list":
        return result(list_audit(store, page=page_from_args(args), sort=args.sort,
            actor=args.actor, action=args.action, entity_type=args.entity_type,
            entity_id=args.entity_id, since=args.since, until=args.until))  # fmt: skip
    if command == "show":
        return result(get_audit_entry(store, args.entry_id))
    if command == "verify":
        return result(verify_audit(store))
    if command == "export":
        return result(export_audit(store, actor=args.actor, entity_type=args.entity_type,
                                   entity_id=args.entity_id, filter_actor=args.filter_actor,
                                   since=args.since, until=args.until))  # fmt: skip
    raise ValidationError(f"unknown audit command: {command}")


_HANDLERS = {"user": _handle_user, "perm": _handle_perm,
             "dq": _handle_dq, "audit": _handle_audit}  # fmt: skip


def handle_access_command(args: argparse.Namespace) -> Result:
    config = from_env(db_override=args.db)
    configure_runtime(log_level=config.log_level, sentry_dsn=config.sentry_dsn,
                      command=args.command)  # fmt: skip
    store = Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms).open()
    try:
        apply_migrations(store)
        return _HANDLERS[args.command](store, args)
    finally:
        store.close()
