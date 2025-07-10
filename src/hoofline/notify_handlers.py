"""Dispatch for ``notify`` / ``digest`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import notifications
from hoofline.config import from_env as load_config
from hoofline.errors import ValidationError
from hoofline.feed_cli import _page, _result
from hoofline.observability import configure_runtime as configure
from hoofline.schema import apply_migrations as migrate
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def _handle_rule(store: Store, args: argparse.Namespace) -> Result:
    command = args.rule_command
    if command == "set":
        return _result(notifications.set_rule(
            store, actor=args.actor, code=args.code, event=args.event,
            channel=args.channel, lead_days=args.lead_days,
            enabled=not args.disabled, description=args.description))
    if command == "list":
        return _result(notifications.list_rules(
            store, page=_page(args), sort=args.sort, event=args.event,
            channel=args.channel, enabled=args.enabled))
    if command == "show":
        return _result(notifications.get_rule(store, args.code))
    if command in ("enable", "disable"):
        return _result(notifications.set_rule_enabled(
            store, actor=args.actor, code=args.code, enabled=command == "enable"))
    raise ValidationError(f"unknown rule command: {command}")


def _handle_schedule(store: Store, args: argparse.Namespace) -> Result:
    command = args.schedule_command
    if command == "set":
        return _result(notifications.set_schedule(
            store, actor=args.actor, code=args.code, cron=args.cron,
            enabled=not args.disabled, description=args.description))
    if command == "list":
        return _result(notifications.list_schedules(
            store, page=_page(args), sort=args.sort, enabled=args.enabled))
    if command == "show":
        return _result(notifications.get_schedule(store, args.code))
    if command in ("enable", "disable"):
        return _result(notifications.set_schedule_enabled(
            store, actor=args.actor, code=args.code, enabled=command == "enable"))
    raise ValidationError(f"unknown schedule command: {command}")
