"""Dispatch for ``insurance`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import insurance
from hoofline.cli_common import Result, migrated_store
from hoofline.cli_common import page_of as _page
from hoofline.cli_common import result as _result
from hoofline.errors import ValidationError
from hoofline.records import utc_today
from hoofline.store import Store


def _handle_policy(store: Store, args: argparse.Namespace) -> Result:
    command = args.policy_command
    if command == "add":
        return _result(insurance.add_policy(
            store, actor=args.actor, horse_ref=args.horse, owner_ref=args.owner,
            insurer=args.insurer, policy_number=args.policy_number,
            starts_on=args.starts_on, ends_on=args.ends_on,
            premium_cents=args.premium_cents, sum_insured_cents=args.sum_insured_cents,
            excess_cents=args.excess_cents))
    if command == "show":
        return _result(insurance.get_policy(store, args.ref))
    if command == "list":
        return _result(insurance.list_policies(
            store, page=_page(args), sort=args.sort, status=args.status,
            horse_ref=args.horse, owner_ref=args.owner, insurer=args.insurer,
            expiring_before=args.expiring_before))
    moves = {"activate": lambda: insurance.activate_policy(
                 store, actor=args.actor, ref=args.ref, on=args.on),
             "lapse": lambda: insurance.lapse_policy(
                 store, actor=args.actor, ref=args.ref, note=args.note),
             "reinstate": lambda: insurance.reinstate_policy(
                 store, actor=args.actor, ref=args.ref, on=args.on),
             "expire": lambda: insurance.expire_policy(
                 store, actor=args.actor, ref=args.ref, on=args.on),
             "cancel": lambda: insurance.cancel_policy(
                 store, actor=args.actor, ref=args.ref, reason=args.reason)}
    if command in moves:
        return _result(moves[command]())
    raise ValidationError(f"unknown policy command: {command}")

