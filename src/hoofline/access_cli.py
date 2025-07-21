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
