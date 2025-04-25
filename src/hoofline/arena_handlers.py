"""Dispatch for ``arena`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import arena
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


def _handle_arena(store: Store, args: argparse.Namespace) -> Result:
    command = args.arena_command
    if command == "add":
        return _result(
            arena.add_arena(
                store,
                actor=args.actor,
                name=args.name,
                surface=args.surface,
                indoor=args.indoor,
                capacity_horses=args.capacity_horses,
            )
        )
    if command == "list":
        return _result(
            arena.list_arenas(
                store, page=_page(args), sort=args.sort, status=args.status, surface=args.surface
            )
        )
    if command == "show":
        return _result(arena.get_arena(store, args.ref))
    if command in ("maintenance", "reopen", "retire"):
        status = {"maintenance": "maintenance", "reopen": "active", "retire": "retired"}[command]
        return _result(arena.set_arena_status(store, actor=args.actor, ref=args.ref, status=status))
    raise ValidationError(f"unknown arena command: {command}")


def _handle_rate(store: Store, args: argparse.Namespace) -> Result:
    if args.rate_command == "set":
        return _result(
            arena.set_arena_rate(
                store,
                actor=args.actor,
                arena_ref=args.arena,
                purpose=args.purpose,
                hourly_cents=args.hourly_cents,
                tax_bp=args.tax_bp,
            )
        )
    if args.rate_command == "list":
        return _result(
            arena.list_arena_rates(
                store,
                page=_page(args),
                sort=args.sort,
                arena_ref=args.arena,
                purpose=args.purpose,
            )
        )
    raise ValidationError(f"unknown arena rate command: {args.rate_command}")


def _handle_booking(store: Store, args: argparse.Namespace) -> Result:
    command = args.arena_command
    if command == "book":
        return _result(
            arena.book_arena(
                store,
                actor=args.actor,
                arena_ref=args.arena,
                owner_ref=args.owner,
                starts_at=args.starts_at,
                ends_at=args.ends_at,
                purpose=args.purpose,
                riders_count=args.riders,
                confirm=args.confirm,
                notes=args.notes,
                at=args.at,
            )
        )
    if command == "bookings":
        return _result(
            arena.list_bookings(
                store,
                page=_page(args),
                sort=args.sort,
                arena_ref=args.arena,
                owner_ref=args.owner,
                status=args.status,
                purpose=args.purpose,
            )
        )
    if command == "booking":
        return _result(arena.get_booking(store, args.ref))
    raise ValidationError(f"unknown arena booking command: {command}")


def _handle_booking_action(store: Store, args: argparse.Namespace) -> Result:
    command = args.arena_command
    if command == "confirm":
        return _result(arena.confirm_booking(store, actor=args.actor, ref=args.ref, at=args.at))
    if command == "complete":
        return _result(arena.complete_booking(store, actor=args.actor, ref=args.ref, at=args.at))
    if command == "cancel":
        return _result(
            arena.cancel_booking(
                store, actor=args.actor, ref=args.ref, at=args.at, reason=args.reason
            )
        )
    if command == "sweep-holds":
        return _result(arena.sweep_holds(store, actor=args.actor, at=args.at))
    raise ValidationError(f"unknown arena booking action: {command}")


def _handle_block(store: Store, args: argparse.Namespace) -> Result:
    command = args.block_command
    if command == "add":
        return _result(
            arena.add_block(
                store,
                actor=args.actor,
                arena_ref=args.arena,
                starts_at=args.starts_at,
                ends_at=args.ends_at,
                kind=args.kind,
                reason=args.reason,
            )
        )
    if command == "list":
        return _result(
            arena.list_blocks(
                store,
                page=_page(args),
                sort=args.sort,
                arena_ref=args.arena,
                status=args.status,
                kind=args.kind,
            )
        )
    if command == "show":
        return _result(arena.get_block(store, args.ref))
    if command == "cancel":
        return _result(
            arena.cancel_block(store, actor=args.actor, ref=args.ref, reason=args.reason)
        )
    raise ValidationError(f"unknown arena block command: {command}")


def _handle_series(store: Store, args: argparse.Namespace) -> Result:
    command = args.series_command
    if command == "create":
        return _result(
            arena.create_series(
                store,
                actor=args.actor,
                arena_ref=args.arena,
                owner_ref=args.owner,
                purpose=args.purpose,
                weekday=args.weekday,
                start_time=args.start_time,
                duration_min=args.duration_min,
                from_date=args.from_date,
                to_date=args.to_date,
                riders_count=args.riders,
                skip_conflicts=args.skip_conflicts,
                notes=args.notes,
            )
        )
    if command == "list":
        return _result(
            arena.list_series(
                store, page=_page(args), sort=args.sort, arena_ref=args.arena, status=args.status
            )
        )
    if command == "show":
        return _result(arena.get_series(store, args.ref))
    if command == "cancel":
        return _result(
            arena.cancel_series(store, actor=args.actor, ref=args.ref, reason=args.reason)
        )
    raise ValidationError(f"unknown arena series command: {command}")


def handle_arena_command(args: argparse.Namespace) -> Result:
    """Dispatch an ``arena`` invocation; migrations apply first."""
    config = from_env(db_override=args.db)
    configure_runtime(log_level=config.log_level, sentry_dsn=config.sentry_dsn, command="arena")
    store = Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms).open()
    try:
        apply_migrations(store)
        command = args.arena_command
        if command in ("add", "list", "show", "maintenance", "reopen", "retire"):
            return _handle_arena(store, args)
        if command == "rate":
            return _handle_rate(store, args)
        if command in ("book", "bookings", "booking"):
            return _handle_booking(store, args)
        if command in ("confirm", "complete", "cancel", "sweep-holds"):
            return _handle_booking_action(store, args)
        if command == "block":
            return _handle_block(store, args)
        if command == "series":
            return _handle_series(store, args)
        if command == "timetable":
            return _result(
                arena.timetable(
                    store, arena_ref=args.arena, on_date=args.date, page=_page(args), sort=args.sort
                )
            )
        if command == "metrics":
            return _result(arena.arena_metrics(store))
        raise ValidationError(f"unknown arena command: {command}")
    finally:
        store.close()
