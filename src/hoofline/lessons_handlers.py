"""Dispatch for ``instructor`` / ``lesson`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import lesson
from hoofline.config import from_env
from hoofline.errors import ValidationError
from hoofline.feed_cli import _render
from hoofline.observability import bind_context, configure_logging
from hoofline.records import Page
from hoofline.schema import apply_migrations
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def _result(payload: dict[str, object]) -> Result:
    return payload, _render(payload), 0


def _page(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def _parse_riders(specs: list[str]) -> list[lesson.RiderInput]:
    riders: list[lesson.RiderInput] = []
    for spec in specs:
        parts = spec.split(":")
        if len(parts) not in (2, 3) or not all(part.strip() for part in parts):
            raise ValidationError("rider must be OWNER_REF:NAME[:HORSE_REF]", detail=spec)
        riders.append((parts[0], parts[1], parts[2] if len(parts) == 3 else None))
    return riders


def _handle_instructor(store: Store, args: argparse.Namespace) -> Result:
    command = args.instructor_command
    if command == "add":
        return _result(
            lesson.add_instructor(
                store,
                actor=args.actor,
                name=args.name,
                qualifications=args.qualifications,
                hourly_cents=args.hourly_cents,
            )
        )
    if command == "list":
        return _result(
            lesson.list_instructors(
                store, page=_page(args), sort=args.sort, status=args.status
            )
        )
    if command == "show":
        return _result(lesson.get_instructor(store, args.ref))
    if command in ("activate", "deactivate"):
        status = "active" if command == "activate" else "inactive"
        return _result(
            lesson.set_instructor_status(
                store, actor=args.actor, ref=args.ref, status=status
            )
        )
    if command == "pay":
        return _result(
            lesson.instructor_pay(
                store,
                instructor_ref=args.ref,
                from_date=args.from_date,
                to_date=args.to_date,
            )
        )
    raise ValidationError(f"unknown instructor command: {command}")


def _handle_type(store: Store, args: argparse.Namespace) -> Result:
    if args.type_command == "set":
        return _result(
            lesson.set_lesson_type(
                store,
                actor=args.actor,
                code=args.code,
                name=args.name,
                duration_min=args.duration_min,
                price_cents=args.price_cents,
                max_riders=args.max_riders,
                tax_bp=args.tax_bp,
            )
        )
    if args.type_command == "list":
        return _result(lesson.list_lesson_types(store, page=_page(args), sort=args.sort))
    if args.type_command == "show":
        return _result(lesson.get_lesson_type(store, args.code))
    raise ValidationError(f"unknown lesson type command: {args.type_command}")


def _handle_package(store: Store, args: argparse.Namespace) -> Result:
    if args.package_command == "sell":
        return _result(
            lesson.sell_package(
                store,
                actor=args.actor,
                owner_ref=args.owner,
                type_code=args.type,
                credits_total=args.credits,
                expires_on=args.expires_on,
                price_cents=args.price_cents,
            )
        )
    if args.package_command == "balance":
        return _result(lesson.package_balance(store, args.ref))
    if args.package_command == "list":
        return _result(
            lesson.list_packages(
                store, page=_page(args), sort=args.sort, owner_ref=args.owner
            )
        )
    raise ValidationError(f"unknown lesson package command: {args.package_command}")


def _handle_lesson(store: Store, args: argparse.Namespace) -> Result:
    command = args.lesson_command
    if command == "type":
        return _handle_type(store, args)
    if command == "package":
        return _handle_package(store, args)
    if command == "book":
        return _result(
            lesson.book_lesson(
                store,
                actor=args.actor,
                type_code=args.type,
                instructor_ref=args.instructor,
                starts_at=args.starts_at,
                riders=_parse_riders(args.rider),
                horse_ref=args.horse,
                package_ref=args.package,
                notes=args.notes,
            )
        )
    if command == "list":
        return _result(
            lesson.list_lessons(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                instructor_ref=args.instructor,
            )
        )
    if command == "show":
        return _result(lesson.get_lesson(store, args.ref))
    if command == "metrics":
        return _result(lesson.lesson_metrics(store))
    return _handle_lesson_action(store, args)


def _handle_lesson_action(store: Store, args: argparse.Namespace) -> Result:
    command = args.lesson_command
    if command == "add-rider":
        return _result(
            lesson.add_rider(
                store,
                actor=args.actor,
                ref=args.ref,
                owner_ref=args.owner,
                rider_name=args.rider_name,
                horse_ref=args.horse,
            )
        )
    if command == "complete":
        return _result(lesson.complete_lesson(store, actor=args.actor, ref=args.ref, at=args.at))
    if command == "no-show":
        return _result(lesson.no_show_lesson(store, actor=args.actor, ref=args.ref, at=args.at))
    if command == "cancel":
        return _result(
            lesson.cancel_lesson(
                store,
                actor=args.actor,
                ref=args.ref,
                at=args.at,
                reason=args.reason,
                waive=args.waive,
            )
        )
    if command == "note":
        return _result(
            lesson.note_lesson(store, actor=args.actor, ref=args.ref, notes=args.notes)
        )
    raise ValidationError(f"unknown lesson command: {command}")


def handle_lesson_command(args: argparse.Namespace) -> Result:
    """Dispatch an ``instructor``/``lesson`` invocation."""
    config = from_env(db_override=args.db)
    configure_logging(config.log_level)
    bind_context(command=args.command)
    store = Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms).open()
    try:
        apply_migrations(store)
        if args.command == "instructor":
            return _handle_instructor(store, args)
        return _handle_lesson(store, args)
    finally:
        store.close()
