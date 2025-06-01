"""CLI parsers for ``notify`` and ``digest``.
Global flags precede the subcommand: ``hoofline --db yard.db --json
notify sweep --actor jo``. Text mirrors JSON exactly; mutations
require ``--actor``. Handlers: :mod:`hoofline.notify_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import notifications
from hoofline.feed_cli import _actor, _page_args


def _toggle_parsers(sub: argparse._SubParsersAction, noun: str) -> None:  # type: ignore[type-arg]
    for name in ("enable", "disable"):
        change = sub.add_parser(name, help=f"{name} a {noun}")
        _actor(change)
        change.add_argument("code")


def _rule_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = commands.add_parser("rule", help="notification rules").add_subparsers(
        dest="rule_command", required=True)
    set_rule = sub.add_parser("set", help="create or replace a rule")
    _actor(set_rule)
    set_rule.add_argument("--code", required=True)
    set_rule.add_argument("--event", required=True, choices=notifications.EVENTS)
    set_rule.add_argument("--channel", required=True, choices=notifications.CHANNELS)
    set_rule.add_argument("--lead-days", type=int, required=True)  # 0..365
    set_rule.add_argument("--description")
    set_rule.add_argument("--disabled", action="store_true", help="rule starts disabled")
    listing = sub.add_parser("list", help="list rules")
    listing.add_argument("--event", choices=notifications.EVENTS)
    listing.add_argument("--channel", choices=notifications.CHANNELS)
    listing.add_argument("--enabled", action=argparse.BooleanOptionalAction)  # tri-state
    _page_args(listing, "code")
    sub.add_parser("show", help="show one rule").add_argument("code")
    _toggle_parsers(sub, "rule")


def _schedule_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = commands.add_parser("schedule", help="reminder schedules").add_subparsers(
        dest="schedule_command", required=True)
    set_schedule = sub.add_parser("set", help="create or replace a schedule")
    _actor(set_schedule)
    set_schedule.add_argument("--code", required=True)
    set_schedule.add_argument("--cron", required=True, help="5-field cron-like")
    set_schedule.add_argument("--description")
    set_schedule.add_argument("--disabled", action="store_true", help="starts disabled")
    listing = sub.add_parser("list", help="list schedules")
    listing.add_argument("--enabled", action=argparse.BooleanOptionalAction)
    _page_args(listing, "code")
    sub.add_parser("show", help="show one schedule").add_argument("code")
    _toggle_parsers(sub, "schedule")
