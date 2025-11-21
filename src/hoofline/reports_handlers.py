"""Dispatch for ``report`` CLI commands."""

from __future__ import annotations

import argparse
from datetime import timedelta

from hoofline import reports
from hoofline.cli_common import Result
from hoofline.cli_common import page_of as _page
from hoofline.cli_common import result as _result
from hoofline.config import from_env
from hoofline.errors import ValidationError
from hoofline.observability import configure_runtime
from hoofline.reports_cli import ANALYTICS
from hoofline.schema import apply_migrations
from hoofline.store import Store


def _as_of(args: argparse.Namespace) -> str:
    _, end = reports.period(args.period_start, args.period_end)
    return args.as_of or (end - timedelta(days=1)).isoformat()  # last day in period


def _params(args: argparse.Namespace) -> dict[str, object] | None:
    params: dict[str, object] = {}
    if getattr(args, "group_by", None) is not None:
        params["group_by"] = args.group_by
    if getattr(args, "limit_rows", None) is not None:
        params["limit_rows"] = args.limit_rows
    return params or None


def _handle_definition(store: Store, args: argparse.Namespace) -> Result:
    command = args.definition_command
    if command == "set":
        return _result(reports.set_definition(
            store, actor=args.actor, code=args.code, name=args.name, kind=args.kind,
            description=args.description, params=_params(args)))
    if command == "list":
        return _result(reports.list_definitions(
            store, page=_page(args), sort=args.sort, kind=args.kind, status=args.status))
    if command == "show":
        return _result(reports.get_definition(store, args.code))
    if command in ("archive", "reactivate"):
        status = "archived" if command == "archive" else "active"
        return _result(reports.set_definition_status(
            store, actor=args.actor, code=args.code, status=status))
    raise ValidationError(f"unknown definition command: {command}")


def _handle_analytics(store: Store, args: argparse.Namespace) -> Result:
    kind = args.report_command.replace("-", "_")
    return _result(reports.compute(
        store, kind=kind, period_start=args.period_start, period_end=args.period_end,
        as_of=_as_of(args), params=_params(args)))


def _handle_runs(store: Store, args: argparse.Namespace) -> Result:
    if args.runs_command == "list":
        return _result(reports.list_runs(store, page=_page(args), sort=args.sort, kind=args.kind,
                                         status=args.status, definition=args.definition))
    if args.runs_command == "show":
        return _result(reports.get_run(store, args.ref))
    raise ValidationError(f"unknown runs command: {args.runs_command}")  # argparse guards


def _handle_kpi(store: Store, args: argparse.Namespace) -> Result:
    if args.kpi_command == "list":
        return _result(reports.list_kpis(store, page=_page(args), sort=args.sort,
                                         metric=args.metric, run_ref=args.run))
    if args.kpi_command == "show":
        return _result(reports.get_kpi(store, args.ref))
    if args.kpi_command == "snapshot":
        return _result(reports.snapshot_kpis(store, actor=args.actor,
                                             period_start=args.period_start,
                                             period_end=args.period_end, as_of=_as_of(args)))
    raise ValidationError(f"unknown kpi command: {args.kpi_command}")


def handle_report_command(args: argparse.Namespace) -> Result:
    config = from_env(db_override=args.db)  # migrations apply idempotently below
    configure_runtime(log_level=config.log_level, sentry_dsn=config.sentry_dsn, command="report")
    store = Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms).open()
    try:
        apply_migrations(store)
        command = args.report_command
        if command == "definition":
            return _handle_definition(store, args)
        if command in ANALYTICS:
            return _handle_analytics(store, args)
        if command == "run":
            return _result(reports.run_definition(
                store, actor=args.actor, code=args.code, period_start=args.period_start,
                period_end=args.period_end, as_of=_as_of(args)))
        if command == "runs":
            return _handle_runs(store, args)
        if command == "kpi":
            return _handle_kpi(store, args)
        if command == "metrics":
            return _result(reports.report_metrics(store))
        raise ValidationError(f"unknown report command: {command}")
    finally:
        store.close()  # always release the connection
