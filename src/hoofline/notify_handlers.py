"""Dispatch for ``notify`` / ``digest`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import notifications
from hoofline.cli_common import Result, migrated_store
from hoofline.cli_common import page_of as _page
from hoofline.cli_common import result as _result
from hoofline.errors import ValidationError
from hoofline.store import Store


def _handle_rule(store: Store, args: argparse.Namespace) -> Result:
    command = args.rule_command
    if command == "set":
        return _result(
            notifications.set_rule(
                store,
                actor=args.actor,
                code=args.code,
                event=args.event,
                channel=args.channel,
                lead_days=args.lead_days,
                enabled=not args.disabled,
                description=args.description,
            )
        )
    if command == "list":
        return _result(
            notifications.list_rules(
                store,
                page=_page(args),
                sort=args.sort,
                event=args.event,
                channel=args.channel,
                enabled=args.enabled,
            )
        )
    if command == "show":
        return _result(notifications.get_rule(store, args.code))
    if command in ("enable", "disable"):
        return _result(
            notifications.set_rule_enabled(
                store, actor=args.actor, code=args.code, enabled=command == "enable"
            )
        )
    raise ValidationError(f"unknown rule command: {command}")


def _handle_schedule(store: Store, args: argparse.Namespace) -> Result:
    command = args.schedule_command
    if command == "set":
        return _result(
            notifications.set_schedule(
                store,
                actor=args.actor,
                code=args.code,
                cron=args.cron,
                enabled=not args.disabled,
                description=args.description,
            )
        )
    if command == "list":
        return _result(
            notifications.list_schedules(
                store, page=_page(args), sort=args.sort, enabled=args.enabled
            )
        )
    if command == "show":
        return _result(notifications.get_schedule(store, args.code))
    if command in ("enable", "disable"):
        return _result(
            notifications.set_schedule_enabled(
                store, actor=args.actor, code=args.code, enabled=command == "enable"
            )
        )
    raise ValidationError(f"unknown schedule command: {command}")


def _handle_notify(store: Store, args: argparse.Namespace) -> Result:
    command = args.notify_command
    if command == "rule":
        return _handle_rule(store, args)
    if command == "schedule":
        return _handle_schedule(store, args)
    if command == "queue":
        return _result(
            notifications.queue_notification(
                store,
                actor=args.actor,
                rule=args.rule,
                entity_type=args.entity_type,
                entity_id=args.entity_id,
                recipient=args.recipient,
                subject=args.subject,
                body=args.body,
                due_at=args.due_at,
                dedupe=args.dedupe_key,
                at=args.at,
            )
        )
    if command == "sweep":
        return _result(
            notifications.sweep(
                store, actor=args.actor, today=args.today, schedule=args.schedule, at=args.at
            )
        )
    if command == "list":
        return _result(
            notifications.list_notifications(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                channel=args.channel,
                event=args.event,
                rule=args.rule,
                entity_type=args.entity_type,
            )
        )
    if command == "show":
        return _result(notifications.get_notification(store, args.ref))
    if command == "send-pending":
        return _result(
            notifications.send_pending(store, actor=args.actor, at=args.at, limit=args.limit)
        )
    if command == "suppress":
        return _result(
            notifications.suppress_notification(
                store, actor=args.actor, ref=args.ref, reason=args.reason
            )
        )
    if command == "retry":
        return _result(notifications.retry_notification(store, actor=args.actor, ref=args.ref))
    if command == "deliveries":
        return _result(
            notifications.list_deliveries(
                store, page=_page(args), sort=args.sort, ref=args.ref, result=args.result
            )
        )
    if command == "metrics":
        return _result(notifications.notification_metrics(store))
    raise ValidationError(f"unknown notify command: {command}")


def _handle_digest(store: Store, args: argparse.Namespace) -> Result:
    command = args.digest_command
    if command == "generate":
        return _result(
            notifications.generate_digest(
                store, actor=args.actor, period=args.period, replace=args.replace, at=args.at
            )
        )
    if command == "show":
        return _result(notifications.get_digest(store, args.period))
    if command == "list":
        return _result(notifications.list_digests(store, page=_page(args), sort=args.sort))
    raise ValidationError(f"unknown digest command: {command}")


def handle_notify_command(args: argparse.Namespace) -> Result:
    """Dispatch a ``notify``/``digest`` invocation."""
    with migrated_store(args) as store:
        if args.command == "digest":
            return _handle_digest(store, args)
        return _handle_notify(store, args)
