"""Dispatch for ``vehicle`` / ``hire-box`` / ``transport`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import transport
from hoofline.config import from_env as load_config
from hoofline.errors import ValidationError
from hoofline.feed_cli import _render as render_payload
from hoofline.observability import configure_runtime as configure
from hoofline.records import Page as PageRequest
from hoofline.schema import apply_migrations as migrate
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def _result(payload: dict[str, object]) -> Result:
    return payload, render_payload(payload), 0


def _page(args: argparse.Namespace) -> PageRequest:
    return PageRequest(limit=args.limit, offset=args.offset)


def _handle_vehicle(store: Store, args: argparse.Namespace) -> Result:
    command = args.vehicle_command
    if command == "add":
        return _result(
            transport.add_vehicle(
                store,
                actor=args.actor,
                name=args.name,
                kind=args.kind,
                capacity_horses=args.capacity_horses,
                plate=args.plate,
                base_cents=args.base_cents,
                per_km_cents=args.per_km_cents,
            )
        )
    if command == "list":
        return _result(
            transport.list_vehicles(
                store, page=_page(args), sort=args.sort, status=args.status, kind=args.kind
            )
        )
    if command == "show":
        return _result(transport.get_vehicle(store, args.ref))
    if command in ("activate", "maintenance", "retire"):
        status = {"activate": "active", "maintenance": "maintenance", "retire": "retired"}[command]
        return _result(
            transport.set_vehicle_status(store, actor=args.actor, ref=args.ref, status=status)
        )
    if command == "rates":
        return _result(
            transport.set_vehicle_rates(
                store,
                actor=args.actor,
                ref=args.ref,
                base_cents=args.base_cents,
                per_km_cents=args.per_km_cents,
            )
        )
    raise ValidationError(f"unknown vehicle command: {command}")


def _handle_hire_box(store: Store, args: argparse.Namespace) -> Result:
    command = args.hire_box_command
    if command == "add":
        return _result(
            transport.add_hire_box(
                store,
                actor=args.actor,
                name=args.name,
                capacity_horses=args.capacity_horses,
                daily_cents=args.daily_cents,
            )
        )
    if command == "list":
        return _result(
            transport.list_hire_boxes(store, page=_page(args), sort=args.sort, status=args.status)
        )
    if command == "show":
        return _result(transport.get_hire_box(store, args.ref))
    if command in ("available", "maintenance", "retire"):
        status = "retired" if command == "retire" else command
        return _result(
            transport.set_hire_box_status(store, actor=args.actor, ref=args.ref, status=status)
        )
    if command == "rate":
        return _result(
            transport.set_hire_box_rate(
                store, actor=args.actor, ref=args.ref, daily_cents=args.daily_cents
            )
        )
    raise ValidationError(f"unknown hire-box command: {command}")


def _handle_book_list_show(store: Store, args: argparse.Namespace) -> Result:
    command = args.transport_command
    if command == "book":
        return _result(
            transport.book_transport(
                store,
                actor=args.actor,
                vehicle_ref=args.vehicle,
                owner_ref=args.owner,
                starts_at=args.starts_at,
                ends_at=args.ends_at,
                purpose=args.purpose,
                horse_refs=args.horse,
                driver_username=args.driver,
                external_driver=args.external_driver,
                hire_box_refs=args.hire_box,
            )
        )
    if command == "list":
        return _result(
            transport.list_bookings(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                vehicle_ref=args.vehicle,
                owner_ref=args.owner,
            )
        )
    if command == "show":
        return _result(transport.get_booking(store, args.ref))
    if command == "metrics":
        return _result(transport.transport_metrics(store))
    if command == "manifest":
        return _result(transport.manifest(store, args.ref))
    if command == "legs":
        return _result(transport.booking_legs(store, args.ref))
    if command == "charge":
        return _result(transport.show_charge(store, args.ref))
    raise ValidationError(f"unknown transport command: {command}")


def _handle_transport_action(store: Store, args: argparse.Namespace) -> Result:
    command = args.transport_command
    if command == "confirm":
        return _result(transport.confirm_booking(store, actor=args.actor, ref=args.ref, at=args.at))
    if command == "start":
        return _result(transport.start_booking(store, actor=args.actor, ref=args.ref, at=args.at))
    if command == "complete":
        return _result(
            transport.complete_booking(store, actor=args.actor, ref=args.ref, at=args.at)
        )
    if command == "cancel":
        return _result(
            transport.cancel_booking(
                store, actor=args.actor, ref=args.ref, at=args.at, reason=args.reason
            )
        )
    if command == "no-show":
        return _result(
            transport.no_show_booking(
                store, actor=args.actor, ref=args.ref, at=args.at, reason=args.reason
            )
        )
    if command == "note":
        return _result(
            transport.note_booking(store, actor=args.actor, ref=args.ref, reason=args.reason)
        )
    if command == "add-horse":
        return _result(
            transport.add_booking_horse(store, actor=args.actor, ref=args.ref, horse_ref=args.horse)
        )
    if command == "add-box":
        return _result(
            transport.add_booking_box(
                store, actor=args.actor, ref=args.ref, hire_box_ref=args.hire_box
            )
        )
    if command == "add-leg":
        return _result(
            transport.add_leg(
                store,
                actor=args.actor,
                ref=args.ref,
                from_place=args.from_place,
                to_place=args.to_place,
                distance_km_x10=args.distance_km_x10,
                depart_at=args.depart_at,
                arrive_at=args.arrive_at,
            )
        )
    return _handle_book_list_show(store, args)


def handle_transport_command(args: argparse.Namespace) -> Result:
    """Dispatch a ``vehicle``/``hire-box``/``transport`` invocation."""
    config = load_config(db_override=args.db)
    configure(log_level=config.log_level, sentry_dsn=config.sentry_dsn, command=args.command)
    store = Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms).open()
    try:
        migrate(store)
        if args.command == "vehicle":
            return _handle_vehicle(store, args)
        if args.command == "hire-box":
            return _handle_hire_box(store, args)
        return _handle_transport_action(store, args)
    finally:
        store.close()
