"""Dispatch for ``staff`` / ``shift`` / ``rota`` / ``leave`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import rota
from hoofline.config import from_env
from hoofline.errors import ValidationError
from hoofline.feed_cli import _render
from hoofline.observability import configure_runtime
from hoofline.records import Page
from hoofline.schema import apply_migrations
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def _result(payload: dict[str, object]) -> Result:
    return payload, _render(payload), 0


def _page(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def _handle_staff(store: Store, args: argparse.Namespace) -> Result:
    command = args.staff_command
    if command in ("add", "update"):
        fields = {
            "actor": args.actor, "name": args.name, "role": args.role,
            "hourly_cents": args.hourly_cents,
            "max_hours_week_x100": args.max_hours_week_x100,
        }
        if command == "add":
            return _result(rota.add_staff(store, **fields))
        return _result(rota.update_staff(store, ref=args.ref, **fields))
    if command == "list":
        return _result(
            rota.list_staff(store, page=_page(args), sort=args.sort,
                            status=args.status, role=args.role)
        )
    if command == "show":
        return _result(rota.get_staff(store, args.ref))
    if command in ("activate", "deactivate"):
        status = "active" if command == "activate" else "inactive"
        return _result(rota.set_staff_status(store, actor=args.actor, ref=args.ref, status=status))
    if command == "pay":
        return _result(
            rota.staff_pay(store, staff_ref=args.ref,
                           from_date=args.from_date, to_date=args.to_date)
        )
    raise ValidationError(f"unknown staff command: {command}")


def _handle_shift(store: Store, args: argparse.Namespace) -> Result:
    command = args.shift_command
    if command == "define":
        return _result(
            rota.define_shift(
                store, actor=args.actor, code=args.code, name=args.name,
                starts_time=args.starts_time, ends_time=args.ends_time,
                break_min=args.break_min, overnight=args.overnight,
            )
        )
    if command == "list":
        return _result(
            rota.list_shifts(store, page=_page(args), sort=args.sort, status=args.status)
        )
    if command == "show":
        return _result(rota.get_shift(store, args.code))
    if command in ("activate", "deactivate"):
        status = "active" if command == "activate" else "inactive"
        return _result(
            rota.set_shift_status(store, actor=args.actor, code=args.code, status=status)
        )
    raise ValidationError(f"unknown shift command: {command}")
