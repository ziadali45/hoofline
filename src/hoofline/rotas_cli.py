"""CLI parsers for ``staff``, ``shift``, ``rota``, and ``leave``.

Global flags precede the subcommand: ``hoofline --db yard.db
--json rota week --staff STF-ABC123 --date 2026-01-05``. Text
output mirrors JSON fields exactly; money stays in USD cents and
caps in hundredths of an hour in both. Mutations require
``--actor``. Handlers live in :mod:`hoofline.rotas_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import rota
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import page_args as _page_args


def _staff_fields(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", required=True, choices=rota.STAFF_ROLES)
    parser.add_argument("--hourly-cents", type=int, required=True)
    parser.add_argument("--max-hours-week-x100", type=int, required=True)


def _add_staff_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    staff = sub.add_parser("staff", help="staff members and pay")
    commands = staff.add_subparsers(dest="staff_command", required=True)
    add = commands.add_parser("add", help="add a staff member")
    _actor(add)
    _staff_fields(add)
    listing = commands.add_parser("list", help="list staff")
    listing.add_argument("--status", choices=rota.STAFF_STATUSES)
    listing.add_argument("--role", choices=rota.STAFF_ROLES)
    _page_args(listing, "name")
    show = commands.add_parser("show", help="show one staff member")
    show.add_argument("ref")
    update = commands.add_parser("update", help="replace staff fields")
    _actor(update)
    update.add_argument("ref")
    _staff_fields(update)
    for name in ("activate", "deactivate"):
        change = commands.add_parser(name, help=f"{name} a staff member")
        _actor(change)
        change.add_argument("ref")
    pay = commands.add_parser("pay", help="approved-entry pay for a period")
    pay.add_argument("ref")
    pay.add_argument("--from", dest="from_date", required=True, help="YYYY-MM-DD")
    pay.add_argument("--to", dest="to_date", required=True, help="YYYY-MM-DD")


def _add_shift_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    shift = sub.add_parser("shift", help="shift definitions")
    commands = shift.add_subparsers(dest="shift_command", required=True)
    define = commands.add_parser("define", help="create or redefine a shift")
    _actor(define)
    define.add_argument("--code", required=True)
    define.add_argument("--name", required=True)
    define.add_argument("--starts-time", required=True, help="HH:MM yard-local")
    define.add_argument("--ends-time", required=True, help="HH:MM yard-local")
    define.add_argument("--break-min", type=int, required=True)
    define.add_argument("--overnight", action="store_true", help="ends next day")
    listing = commands.add_parser("list", help="list shifts")
    listing.add_argument("--status", choices=rota.SHIFT_STATUSES)
    _page_args(listing, "code")
    show = commands.add_parser("show", help="show one shift")
    show.add_argument("code")
    for name in ("activate", "deactivate"):
        change = commands.add_parser(name, help=f"{name} a shift")
        _actor(change)
        change.add_argument("code")


def _overtime_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--overtime", action="store_true", help="exceed weekly cap")
    parser.add_argument("--overtime-reason", help="required with --overtime")


def _add_rota_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    rota_parser = sub.add_parser("rota", help="assignments and time entries")
    commands = rota_parser.add_subparsers(dest="rota_command", required=True)
    assign = commands.add_parser("assign", help="assign staff to a shift")
    _actor(assign)
    assign.add_argument("--staff", required=True, help="staff ref, e.g. STF-ABC123")
    assign.add_argument("--shift", required=True, help="shift code")
    assign.add_argument("--date", required=True, help="YYYY-MM-DD")
    _overtime_args(assign)
    listing = commands.add_parser("list", help="list assignments")
    listing.add_argument("--staff", help="staff ref filter")
    listing.add_argument("--status", choices=rota.ASSIGNMENT_STATUSES)
    listing.add_argument("--from", dest="from_date", help="YYYY-MM-DD")
    listing.add_argument("--to", dest="to_date", help="YYYY-MM-DD")
    _page_args(listing, "date")
    show = commands.add_parser("show", help="show one assignment")
    show.add_argument("ref")
    week = commands.add_parser("week", help="one staff member's week")
    week.add_argument("--staff", required=True, help="staff ref")
    week.add_argument("--date", required=True, help="any YYYY-MM-DD in the week")
    commands.add_parser("metrics", help="aggregate rota metrics")
    _add_rota_actions(commands)


def _add_rota_actions(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    swap = commands.add_parser("swap", help="swap assignment to another staff member")
    _actor(swap)
    swap.add_argument("ref")
    swap.add_argument("--staff", required=True, help="replacement staff ref")
    swap.add_argument("--reason", required=True)
    _overtime_args(swap)
    absent = commands.add_parser("absent", help="mark assignment absent")
    _actor(absent)
    absent.add_argument("ref")
    absent.add_argument("--reason")
    for name in ("clock-in", "clock-out"):
        clock = commands.add_parser(name, help=f"{name} an assignment")
        _actor(clock)
        clock.add_argument("ref")
        clock.add_argument("--at", required=True, help="UTC ISO datetime, whole minutes")
    approve = commands.add_parser("approve", help="approve a closed time entry")
    _actor(approve)
    approve.add_argument("ref")
    approve.add_argument("--approved-minutes", type=int)
    entry = commands.add_parser("entry", help="show the time entry for an assignment")
    entry.add_argument("ref")
    entries = commands.add_parser("entries", help="list time entries")
    entries.add_argument("--staff", help="staff ref filter")
    entries.add_argument("--status", choices=rota.ENTRY_STATUSES)
    _page_args(entries, "clock_in")


def _add_leave_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    leave = sub.add_parser("leave", help="leave requests")
    commands = leave.add_subparsers(dest="leave_command", required=True)
    request = commands.add_parser("request", help="request leave")
    _actor(request)
    request.add_argument("--staff", required=True, help="staff ref")
    request.add_argument("--from", dest="from_date", required=True, help="YYYY-MM-DD")
    request.add_argument("--to", dest="to_date", required=True, help="YYYY-MM-DD")
    request.add_argument("--kind", required=True, choices=rota.LEAVE_KINDS)
    request.add_argument("--reason")
    listing = commands.add_parser("list", help="list leave requests")
    listing.add_argument("--staff", help="staff ref filter")
    listing.add_argument("--status", choices=rota.LEAVE_STATUSES)
    _page_args(listing, "from_date")
    show = commands.add_parser("show", help="show one leave request")
    show.add_argument("ref")
    for name in ("approve", "decline", "cancel"):
        decide = commands.add_parser(name, help=f"{name} a leave request")
        _actor(decide)
        decide.add_argument("ref")
        if name == "cancel":
            decide.add_argument("--reason")


def add_rota_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register ``staff``, ``shift``, ``rota``, and ``leave``."""
    _add_staff_parser(sub)
    _add_shift_parser(sub)
    _add_rota_parser(sub)
    _add_leave_parser(sub)
