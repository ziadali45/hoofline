"""Dispatch for competition/class/entry/result CLI commands."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from hoofline import competition
from hoofline.errors import ValidationError
from hoofline.feed_cli import _render
from hoofline.records import Page
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]
_TARGETS = {"open": "open", "close": "closed", "start": "running", "finish": "finished"}


def _result(payload: dict[str, object]) -> Result:
    return payload, _render(payload), 0


def _page(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def _today(args: argparse.Namespace) -> str:
    return args.today or datetime.now(timezone.utc).date().isoformat()


def _handle_competition(store: Store, args: argparse.Namespace) -> Result:
    command = args.competition_command
    if command in ("create", "update"):
        fields = {"actor": args.actor, "name": args.name, "venue": args.venue,
                  "starts_on": args.starts_on, "ends_on": args.ends_on,
                  "entries_close_on": args.entries_close_on, "notes": args.notes}
        if command == "create":
            return _result(competition.create_competition(store, **fields))  # type: ignore[arg-type]
        return _result(competition.update_competition(store, ref=args.ref, **fields))  # type: ignore[arg-type]
    if command == "list":
        return _result(competition.list_competitions(
            store, page=_page(args), sort=args.sort, status=args.status, venue=args.venue))
    if command == "show":
        return _result(competition.get_competition(store, args.ref))
    if command in _TARGETS:
        return _result(competition.transition_competition(
            store, actor=args.actor, ref=args.ref, target=_TARGETS[command], today=_today(args)))
    if command == "cancel":
        return _result(competition.cancel_competition(
            store, actor=args.actor, ref=args.ref, today=_today(args), reason=args.reason))
    if command == "fees":
        return _result(competition.competition_fees(store, competition_ref=args.ref))
    if command == "metrics":
        return _result(competition.competition_metrics(store))
    raise ValidationError(f"unknown competition command: {command}")


def _handle_class(store: Store, args: argparse.Namespace) -> Result:
    command = args.class_command
    if command == "add":
        return _result(competition.add_class(
            store, actor=args.actor, competition_ref=args.competition, code=args.code,
            name=args.name, entry_fee_cents=args.entry_fee_cents,
            max_entries=args.max_entries))
    if command == "list":
        return _result(competition.list_classes(
            store, competition_ref=args.competition, page=_page(args), sort=args.sort))
    if command == "show":
        return _result(competition.get_class(
            store, competition_ref=args.competition, code=args.code))
    if command == "set-fee":
        return _result(competition.set_class_fee(
            store, actor=args.actor, competition_ref=args.competition, code=args.code,
            entry_fee_cents=args.entry_fee_cents))
    if command == "set-capacity":
        return _result(competition.set_class_capacity(
            store, actor=args.actor, competition_ref=args.competition, code=args.code,
            max_entries=args.max_entries))
    raise ValidationError(f"unknown class command: {command}")


def _handle_entry(store: Store, args: argparse.Namespace) -> Result:
    command = args.entry_command
    if command == "add":
        return _result(competition.add_entry(
            store, actor=args.actor, competition_ref=args.competition,
            class_code=args.class_code, horse_ref=args.horse, rider_name=args.rider_name,
            owner_ref=args.owner, today=_today(args)))
    if command == "list":
        return _result(competition.list_entries(
            store, page=_page(args), sort=args.sort, competition_ref=args.competition,
            class_code=args.class_code, status=args.status))
    if command == "show":
        return _result(competition.get_entry(store, args.ref))
    if command == "withdraw":
        return _result(competition.withdraw_entry(
            store, actor=args.actor, ref=args.ref, today=_today(args), reason=args.reason))
    if command == "start":
        return _result(competition.start_entry(store, actor=args.actor, ref=args.ref))
    if command == "fee":
        return _result(competition.get_entry_fee(store, entry_ref=args.ref))
    if command == "link-invoice":
        return _result(competition.link_entry_invoice(
            store, actor=args.actor, entry_ref=args.ref, invoice_ref=args.invoice))
    raise ValidationError(f"unknown entry command: {command}")
