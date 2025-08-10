"""Dispatch for user/perm/report/dq/audit CLI commands."""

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
from hoofline.cli_common import page_from_args, result
from hoofline.errors import ValidationError
from hoofline.store import Store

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
