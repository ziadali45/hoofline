"""CLI dispatch for ``vacc`` and ``worm`` commands."""

from __future__ import annotations

import argparse

from hoofline import health_records as health
from hoofline.errors import ValidationError
from hoofline.health_cli import Result, page_of_args, result_of, today_of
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
            listing(store, page=page_of_args(args), sort=args.sort,
                    horse_id=args.horse_id, status=args.status)
        )
    if command == "archive":
        if name == "vacc":
            return result_of(health.archive_vacc_programme(
                store, actor=args.actor, horse_id=args.horse_id, vaccine=args.vaccine))
        return result_of(health.archive_worm_programme(
            store, actor=args.actor, horse_id=args.horse_id, product=args.product))
    raise ValidationError(f"unknown programme command: {command}")
