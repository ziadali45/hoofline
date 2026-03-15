"""CLI parsers for ``report``; handlers in :mod:`hoofline.reports_handlers`.

One tree carries both report blocks: analytics/definitions/runs
(90-94, half-open periods) and the access-block KPI snapshots
(82, inclusive periods, ``--save``/``arrears``/``snapshots``).
"""

from __future__ import annotations

import argparse

from hoofline import reports
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import page_args as _page_args
from hoofline.cli_common import period_args as _period
from hoofline.report_common import REPORT_KINDS

ANALYTICS = tuple(kind.replace("_", "-") for kind in reports.KINDS)
# Analytics kinds that also have an access-block KPI payload.
LEGACY_KPI = ("occupancy", "revenue", "lessons", "feed-cost", "health", "staff")


def _period_args(parser: argparse.ArgumentParser) -> None:
    _period(parser)
    parser.add_argument("--as-of", help="YYYY-MM-DD (default: period end minus a day)")


def _definition_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = commands.add_parser("definition", help="saved report definitions").add_subparsers(
        dest="definition_command", required=True
    )
    set_def = sub.add_parser("set", help="create or replace a definition")
    _actor(set_def)
    set_def.add_argument("--code", required=True)
    set_def.add_argument("--name", required=True)
    set_def.add_argument("--kind", required=True, choices=reports.KINDS)
    set_def.add_argument("--description")
    set_def.add_argument("--group-by", choices=reports.GROUPINGS)
    set_def.add_argument("--limit-rows", type=int)
    listing = sub.add_parser("list", help="list definitions")
    listing.add_argument("--kind", choices=reports.KINDS)
    listing.add_argument("--status", choices=reports.STATUSES)
    _page_args(listing, "code")
    sub.add_parser("show", help="show one definition").add_argument("code")
    for name in ("archive", "reactivate"):
        change = sub.add_parser(name, help=f"{name} a definition")
        _actor(change)
        change.add_argument("code")


def _save_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--save", action="store_true", help="save a KPI snapshot")
    parser.add_argument("--actor", help="required with --save")


def _analytics_parsers(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    for name in ANALYTICS:
        parser = commands.add_parser(name, help=f"{name} analytics for a period")
        if name == "health":
            # Access-block health is as-of a date; analytics needs a period.
            parser.add_argument("--from", dest="period_start", help="YYYY-MM-DD")
            parser.add_argument("--to", dest="period_end", help="YYYY-MM-DD")
            parser.add_argument("--as-of", help="YYYY-MM-DD (default: period end minus a day)")
            parser.add_argument("--today", help="YYYY-MM-DD (default: UTC today)")
        else:
            _period_args(parser)
        parser.add_argument("--group-by", choices=reports.GROUPINGS)
        if name in LEGACY_KPI:
            _save_args(parser)


def _run_parsers(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    run = commands.add_parser("run", help="execute a saved definition")
    _actor(run)
    run.add_argument("code")
    _period_args(run)
    runs = commands.add_parser("runs", help="stored report runs").add_subparsers(
        dest="runs_command", required=True
    )
    listing = runs.add_parser("list", help="list runs")
    listing.add_argument("--kind", choices=reports.KINDS)
    listing.add_argument("--status", choices=reports.RUN_STATUSES)
    listing.add_argument("--definition", help="definition code filter")
    _page_args(listing, "-started_at")
    runs.add_parser("show", help="show one run").add_argument("ref")


def _kpi_parsers(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    kpi = commands.add_parser("kpi", help="KPI snapshots").add_subparsers(
        dest="kpi_command", required=True
    )
    listing = kpi.add_parser("list", help="list KPI snapshots")
    listing.add_argument("--metric")
    listing.add_argument("--run", help="run ref filter")
    _page_args(listing, "-as_of")
    kpi.add_parser("show", help="show one KPI snapshot").add_argument("ref")
    snapshot = kpi.add_parser("snapshot", help="snapshot headline KPIs now")
    _actor(snapshot)
    _period_args(snapshot)


def _legacy_parsers(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Access-block arrears KPI and saved snapshots (migration 82)."""
    arrears = commands.add_parser("arrears", help="arrears KPI as of a date")
    arrears.add_argument("--today", help="YYYY-MM-DD (default: UTC today)")
    _save_args(arrears)
    snapshots = commands.add_parser("snapshots", help="list saved KPI snapshots")
    snapshots.add_argument("--kind", choices=REPORT_KINDS)
    _page_args(snapshots, "created_at")
    show = commands.add_parser("snapshot", help="show one KPI snapshot")
    show.add_argument("ref")


def add_report_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register the ``report`` parser tree."""
    parser = sub.add_parser("report", help="reports, KPIs, and analytics")
    commands = parser.add_subparsers(dest="report_command", required=True)
    _definition_parser(commands)
    _analytics_parsers(commands)
    _legacy_parsers(commands)
    _run_parsers(commands)
    _kpi_parsers(commands)
    commands.add_parser("metrics", help="aggregate report metrics")
