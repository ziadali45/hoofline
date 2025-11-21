"""Dispatch for ``report`` CLI commands."""

from __future__ import annotations

import argparse
from datetime import timedelta

from hoofline import reports
from hoofline.cli_common import Result
from hoofline.cli_common import page_of as _page
from hoofline.cli_common import result as _result
from hoofline.errors import ValidationError
from hoofline.store import Store


def _as_of(args: argparse.Namespace) -> str:
    """Explicit --as-of, else the last day inside the period."""
    _, end = reports.period(args.period_start, args.period_end)
    return args.as_of or (end - timedelta(days=1)).isoformat()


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
