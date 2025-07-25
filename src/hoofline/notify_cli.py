"""CLI parsers for ``notify`` and ``digest``.
Global flags precede the subcommand: ``hoofline --db yard.db --json
notify sweep --actor jo``. Text mirrors JSON exactly; mutations
require ``--actor``. Handlers: :mod:`hoofline.notify_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import notifications
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import page_args as _page_args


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


def _queue_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    queue = commands.add_parser("queue", help="queue one notification by hand")
    _actor(queue)
    queue.add_argument("--rule", required=True, help="rule code")
    queue.add_argument("--entity-type", required=True)
    queue.add_argument("--entity-id", required=True)
    queue.add_argument("--recipient", required=True)
    queue.add_argument("--subject", required=True)
    queue.add_argument("--body", required=True)
    queue.add_argument("--due-at", required=True, help="YYYY-MM-DD or ISO datetime")
    queue.add_argument("--dedupe-key", help="default rule|entity|id|due_date")
    queue.add_argument("--at", help="ISO datetime with timezone")


def _notify_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("notify", help="notifications and reminders")
    commands = parser.add_subparsers(dest="notify_command", required=True)
    _rule_parser(commands)
    _schedule_parser(commands)
    _queue_parser(commands)
    sweep = commands.add_parser("sweep", help="generate due notifications")
    _actor(sweep)
    sweep.add_argument("--today", help="YYYY-MM-DD (default UTC today)")
    sweep.add_argument("--schedule", help="schedule code to stamp")
    sweep.add_argument("--at", help="ISO datetime with timezone")
    listing = commands.add_parser("list", help="list notifications")
    listing.add_argument("--status", choices=notifications.STATUSES)
    listing.add_argument("--channel", choices=notifications.CHANNELS)
    listing.add_argument("--event", choices=notifications.EVENTS)
    listing.add_argument("--rule", help="rule code filter")
    listing.add_argument("--entity-type")
    _page_args(listing, "due_at")
    commands.add_parser("show", help="show one notification").add_argument("ref")
    send = commands.add_parser("send-pending", help="attempt queued notifications")
    _actor(send)
    send.add_argument("--at", help="ISO datetime with timezone")
    send.add_argument("--limit", type=int, default=50)
    suppress = commands.add_parser("suppress", help="suppress one notification")
    _actor(suppress)
    suppress.add_argument("ref")
    suppress.add_argument("--reason", required=True)
    retry = commands.add_parser("retry", help="requeue a failed/dead notification")
    _actor(retry)
    retry.add_argument("ref")
    deliveries = commands.add_parser("deliveries", help="list delivery attempts")
    deliveries.add_argument("--ref", help="notification ref filter")
    deliveries.add_argument("--result", choices=notifications.DELIVERY_RESULTS)
    _page_args(deliveries, "attempted_at")
    commands.add_parser("metrics", help="aggregate notification metrics")


def _digest_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    parser = sub.add_parser("digest", help="notification digests")
    commands = parser.add_subparsers(dest="digest_command", required=True)
    generate = commands.add_parser("generate", help="generate a period digest")
    _actor(generate)
    generate.add_argument("--period", required=True,
                          help="YYYY-MM-DD, YYYY-MM, or YYYY-Www")
    generate.add_argument("--replace", action="store_true",
                          help="regenerate an existing period")
    generate.add_argument("--at", help="ISO datetime with timezone")
    commands.add_parser("show", help="show one digest").add_argument("period")
    listing = commands.add_parser("list", help="list digests")
    _page_args(listing, "period_start")


def add_notify_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register ``notify`` and ``digest`` parsers."""
    _notify_parser(sub)
    _digest_parser(sub)
