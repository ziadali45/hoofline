"""CLI parsers for user/perm/report/dq/audit commands (80-84).

Global flags precede the subcommand: ``hoofline --db yard.db
--json user list``. Text mirrors JSON fields exactly; money stays
USD cents. Mutations require ``--actor`` and pass the permission
guard in :mod:`hoofline.cli` before any transaction opens.
"""

from __future__ import annotations

import argparse

from hoofline.access_common import ROLES
from hoofline.cli_common import actor_arg, page_args
from hoofline.dq import ISSUE_STATUSES
from hoofline.report_common import REPORT_KINDS


def _add_user_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("user", help="user accounts and roles")
    commands = parser.add_subparsers(dest="user_command", required=True)
    add = commands.add_parser("add", help="create a user")
    actor_arg(add)
    add.add_argument("username")
    add.add_argument("--display-name", required=True)
    add.add_argument("--role", required=True, choices=ROLES)
    listing = commands.add_parser("list", help="list users")
    listing.add_argument("--role", choices=ROLES)
    listing.add_argument("--active", choices=("yes", "no"))
    page_args(listing, "username")
    show = commands.add_parser("show", help="show one user")
    show.add_argument("username")
    role = commands.add_parser("role", help="change a user's role")
    actor_arg(role)
    role.add_argument("username")
    role.add_argument("--role", required=True, choices=ROLES)
    for name in ("activate", "deactivate"):
        change = commands.add_parser(name, help=f"{name} a user")
        actor_arg(change)
        change.add_argument("username")


def _add_perm_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("perm", help="permission catalog and grants")
    commands = parser.add_subparsers(dest="perm_command", required=True)
    listing = commands.add_parser("list", help="list permissions and holding roles")
    listing.add_argument("--role", choices=ROLES)
    check = commands.add_parser("check", help="check one actor/permission pair")
    check.add_argument("username")
    check.add_argument("permission")
    seed = commands.add_parser("seed", help="seed catalog and role matrix")
    actor_arg(seed)
    for name in ("grant", "revoke"):
        change = commands.add_parser(name, help=f"{name} a role permission")
        actor_arg(change)
        change.add_argument("--role", required=True, choices=ROLES)
        change.add_argument("permission")


def _add_report_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("report", help="KPI reports and snapshots")
    commands = parser.add_subparsers(dest="report_command", required=True)
    for name in ("occupancy", "revenue", "lessons", "feed-cost", "staff"):
        report = commands.add_parser(name, help=f"{name} KPI for a period")
        report.add_argument("--from", dest="from_date", required=True, help="YYYY-MM-DD")
        report.add_argument("--to", dest="to_date", required=True, help="YYYY-MM-DD")
        report.add_argument("--save", action="store_true", help="save a snapshot")
        report.add_argument("--actor", help="required with --save")
    for name in ("arrears", "health"):
        report = commands.add_parser(name, help=f"{name} KPI as of a date")
        report.add_argument("--today", help="YYYY-MM-DD (default: UTC today)")
        report.add_argument("--save", action="store_true", help="save a snapshot")
        report.add_argument("--actor", help="required with --save")
    snapshots = commands.add_parser("snapshots", help="list saved snapshots")
    snapshots.add_argument("--kind", choices=REPORT_KINDS)
    page_args(snapshots, "created_at")
    show = commands.add_parser("snapshot", help="show one snapshot")
    show.add_argument("ref")


def _add_dq_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("dq", help="data-quality checks and issues")
    commands = parser.add_subparsers(dest="dq_command", required=True)
    run = commands.add_parser("run", help="run all checks and upsert issues")
    actor_arg(run)
    run.add_argument("--today", help="YYYY-MM-DD (default: UTC today)")
    listing = commands.add_parser("list", help="list issues")
    listing.add_argument("--status", choices=ISSUE_STATUSES)
    listing.add_argument("--check")
    listing.add_argument("--severity", choices=("low", "medium", "high"))
    page_args(listing, "id")
    show = commands.add_parser("show", help="show one issue")
    show.add_argument("ref")
    for name in ("acknowledge", "resolve", "wontfix"):
        change = commands.add_parser(name, help=f"{name} an issue")
        actor_arg(change)
        change.add_argument("ref")
        change.add_argument("--note")


def _add_audit_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("audit", help="audit log list/verify/export")
    commands = parser.add_subparsers(dest="audit_command", required=True)
    listing = commands.add_parser("list", help="list audit entries")
    listing.add_argument("--actor")
    listing.add_argument("--action")
    listing.add_argument("--entity-type")
    listing.add_argument("--entity-id")
    listing.add_argument("--since", help="YYYY-MM-DD")
    listing.add_argument("--until", help="YYYY-MM-DD")
    page_args(listing, "-id")
    show = commands.add_parser("show", help="show one entry")
    show.add_argument("entry_id", type=int)
    commands.add_parser("verify", help="verify the hash chain")
    export = commands.add_parser("export", help="export JSON lines")
    actor_arg(export)
    export.add_argument("--entity-type")
    export.add_argument("--entity-id")
    export.add_argument("--filter-actor")
    export.add_argument("--since", help="YYYY-MM-DD")
    export.add_argument("--until", help="YYYY-MM-DD")


def add_access_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    _add_user_parser(sub)
    _add_perm_parser(sub)
    _add_report_parser(sub)
    _add_dq_parser(sub)
    _add_audit_parser(sub)
