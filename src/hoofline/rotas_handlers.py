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
            "actor": args.actor,
            "name": args.name,
            "role": args.role,
            "hourly_cents": args.hourly_cents,
            "max_hours_week_x100": args.max_hours_week_x100,
        }
        if command == "add":
            return _result(rota.add_staff(store, **fields))
        return _result(rota.update_staff(store, ref=args.ref, **fields))
    if command == "list":
        return _result(
            rota.list_staff(
                store, page=_page(args), sort=args.sort, status=args.status, role=args.role
            )
        )
    if command == "show":
        return _result(rota.get_staff(store, args.ref))
    if command in ("activate", "deactivate"):
        status = "active" if command == "activate" else "inactive"
        return _result(rota.set_staff_status(store, actor=args.actor, ref=args.ref, status=status))
    if command == "pay":
        return _result(
            rota.staff_pay(
                store, staff_ref=args.ref, from_date=args.from_date, to_date=args.to_date
            )
        )
    raise ValidationError(f"unknown staff command: {command}")


def _handle_shift(store: Store, args: argparse.Namespace) -> Result:
    command = args.shift_command
    if command == "define":
        return _result(
            rota.define_shift(
                store,
                actor=args.actor,
                code=args.code,
                name=args.name,
                starts_time=args.starts_time,
                ends_time=args.ends_time,
                break_min=args.break_min,
                overnight=args.overnight,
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


def _handle_rota(store: Store, args: argparse.Namespace) -> Result:
    command = args.rota_command
    if command == "assign":
        return _result(
            rota.assign_staff(
                store,
                actor=args.actor,
                staff_ref=args.staff,
                shift_code=args.shift,
                date=args.date,
                overtime=args.overtime,
                overtime_reason=args.overtime_reason,
            )
        )
    if command == "list":
        return _result(
            rota.list_assignments(
                store,
                page=_page(args),
                sort=args.sort,
                staff_ref=args.staff,
                status=args.status,
                from_date=args.from_date,
                to_date=args.to_date,
            )
        )
    if command == "show":
        return _result(rota.get_assignment(store, args.ref))
    if command == "week":
        return _result(rota.rota_week(store, staff_ref=args.staff, date=args.date))
    if command == "metrics":
        return _result(rota.rota_metrics(store))
    if command == "swap":
        return _result(
            rota.swap_assignment(
                store,
                actor=args.actor,
                ref=args.ref,
                staff_ref=args.staff,
                reason=args.reason,
                overtime=args.overtime,
                overtime_reason=args.overtime_reason,
            )
        )
    if command == "absent":
        return _result(rota.mark_absent(store, actor=args.actor, ref=args.ref, reason=args.reason))
    return _handle_rota_entry(store, args)


def _handle_rota_entry(store: Store, args: argparse.Namespace) -> Result:
    command = args.rota_command  # clock/approve/entry commands
    if command in ("clock-in", "clock-out"):
        clock = rota.clock_in if command == "clock-in" else rota.clock_out
        return _result(clock(store, actor=args.actor, assignment_ref=args.ref, at=args.at))
    if command == "approve":
        return _result(
            rota.approve_entry(
                store,
                actor=args.actor,
                assignment_ref=args.ref,
                approved_minutes=args.approved_minutes,
            )
        )
    if command == "entry":
        return _result(rota.get_entry(store, args.ref))
    if command == "entries":
        return _result(
            rota.list_entries(
                store, page=_page(args), sort=args.sort, staff_ref=args.staff, status=args.status
            )
        )
    raise ValidationError(f"unknown rota command: {command}")


def _handle_leave(store: Store, args: argparse.Namespace) -> Result:
    command = args.leave_command
    if command == "request":
        return _result(
            rota.request_leave(
                store,
                actor=args.actor,
                staff_ref=args.staff,
                from_date=args.from_date,
                to_date=args.to_date,
                kind=args.kind,
                reason=args.reason,
            )
        )
    if command == "list":
        return _result(
            rota.list_leave(
                store, page=_page(args), sort=args.sort, staff_ref=args.staff, status=args.status
            )
        )
    if command == "show":
        return _result(rota.get_leave(store, args.ref))
    if command in ("approve", "decline", "cancel"):
        status = {"approve": "approved", "decline": "declined", "cancel": "cancelled"}[command]
        return _result(
            rota.decide_leave(
                store,
                actor=args.actor,
                ref=args.ref,
                status=status,
                reason=getattr(args, "reason", None),
            )
        )
    raise ValidationError(f"unknown leave command: {command}")


def handle_rota_command(args: argparse.Namespace) -> Result:
    """Dispatch a ``staff``/``shift``/``rota``/``leave`` invocation."""
    config = from_env(db_override=args.db)
    configure_runtime(
        log_level=config.log_level, sentry_dsn=config.sentry_dsn, command=args.command
    )
    store = Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms).open()
    try:
        apply_migrations(store)
        handlers = {
            "staff": _handle_staff,
            "shift": _handle_shift,
            "rota": _handle_rota,
            "leave": _handle_leave,
        }
        return handlers[args.command](store, args)
    finally:
        store.close()
