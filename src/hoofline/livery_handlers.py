"""Handlers for the ``contract`` CLI group.

Each handler returns the service payload unchanged; the CLI renders
it as JSON or as text mirroring the same fields. No handler clamps,
defaults, or skips: service validation errors propagate with their
typed exit codes.
"""

from __future__ import annotations

import argparse

from hoofline import livery
from hoofline.errors import ValidationError
from hoofline.records import Page
from hoofline.store import Store
from hoofline.yard_cli import render_payload

Result = tuple[dict[str, object], str, int]


def _result(payload: dict[str, object]) -> Result:
    return payload, render_payload(payload), 0


def _page(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def run_contract_command(store: Store, args: argparse.Namespace) -> Result:
    """Dispatch one parsed ``contract`` command to its handler."""
    command = args.contract_command
    if command in ("service", "deposit", "document", "changes"):
        return _result(_run_child(store, args, command))
    return _result(_run_main(store, args, command))


def _run_main(store: Store, args: argparse.Namespace, command: str) -> dict[str, object]:
    if command == "create":
        return livery.create_contract(
            store, actor=args.actor, horse_ref=args.horse, owner_ref=args.owner,
            package=args.package, monthly_cents=args.monthly_cents,
            starts_on=args.starts_on, ends_on=args.ends_on,
            notice_days=args.notice_days,
        )
    if command == "show":
        return livery.get_contract(store, args.ref)
    if command == "list":
        return livery.list_contracts(
            store, page=_page(args), sort=args.sort, status=args.status,
            package=args.package, horse_ref=args.horse, owner_ref=args.owner,
        )
    if command == "metrics":
        return livery.livery_metrics(store)
    return _run_lifecycle(store, args, command)
