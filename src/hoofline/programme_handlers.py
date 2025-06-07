"""CLI dispatch for ``vacc`` and ``worm`` commands."""

from __future__ import annotations

import argparse

from hoofline import health_records as health
from hoofline.errors import ValidationError
from hoofline.feed_cli import Result
from hoofline.feed_cli import _page as page_of_args
from hoofline.feed_cli import _result as result_of
from hoofline.health_cli import today_of
from hoofline.store import Store


def _admin(store: Store, args: argparse.Namespace, name: str) -> Result:
    command = args.programme_command
    if command == "set":
        if name == "vacc":
            return result_of(
                health.set_vacc_programme(
                    store,
                    actor=args.actor,
                    horse_id=args.horse_id,
                    vaccine=args.vaccine,
                    interval_days=args.interval_days,
                    last_on=args.last_on,
                    next_due_on=args.next_due_on,
                )
            )
        return result_of(
            health.set_worm_programme(
                store,
                actor=args.actor,
                horse_id=args.horse_id,
                product=args.product,
                interval_days=args.interval_days,
                last_on=args.last_on,
                next_due_on=args.next_due_on,
            )
        )
    if command == "list":
        listing = health.list_vacc_programmes if name == "vacc" else health.list_worm_programmes
        return result_of(
            listing(
                store,
                page=page_of_args(args),
                sort=args.sort,
                horse_id=args.horse_id,
                status=args.status,
            )
        )
    if command == "archive":
        if name == "vacc":
            return result_of(
                health.archive_vacc_programme(
                    store, actor=args.actor, horse_id=args.horse_id, vaccine=args.vaccine
                )
            )
        return result_of(
            health.archive_worm_programme(
                store, actor=args.actor, horse_id=args.horse_id, product=args.product
            )
        )
    raise ValidationError(f"unknown programme command: {command}")


def handle_programme(store: Store, args: argparse.Namespace, name: str) -> Result:
    """Shared vacc/worm dispatch; ``name`` selects the wrapper set."""
    command = getattr(args, f"{name}_command")
    if command == "programme":
        return _admin(store, args, name)
    if command == "record":
        if name == "vacc":
            return result_of(
                health.record_vaccination(
                    store,
                    actor=args.actor,
                    horse_id=args.horse_id,
                    vaccine=args.vaccine,
                    given_on=args.given_on,
                    batch=args.batch,
                    given_by=args.given_by,
                )
            )
        return result_of(
            health.record_worming(
                store,
                actor=args.actor,
                horse_id=args.horse_id,
                product=args.product,
                given_on=args.given_on,
                dose_mg=args.dose_mg,
                weight_kg_x10=args.weight_kg_x10,
            )
        )
    if command == "due":
        due = health.vacc_due if name == "vacc" else health.worm_due
        items = due(
            store, today=today_of(args), window_days=args.window_days, horse_id=args.horse_id
        )
        return result_of(
            {
                "today": today_of(args),
                "window_days": args.window_days,
                "items": items,
                "total": len(items),
                "overdue": sum(1 for item in items if item["overdue"]),
            }
        )
    if command == "records":
        listing = health.list_vacc_records if name == "vacc" else health.list_worm_records
        return result_of(
            listing(store, page=page_of_args(args), sort=args.sort, horse_id=args.horse_id)
        )
    raise ValidationError(f"unknown {name} command: {command}")
