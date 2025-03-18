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
from hoofline.feed_cli import _actor, _page_args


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
