"""Dispatch for ``vehicle`` / ``hire-box`` / ``transport`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import transport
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


def _handle_vehicle(store: Store, args: argparse.Namespace) -> Result:
    command = args.vehicle_command
    if command == "add":
        return _result(transport.add_vehicle(
            store, actor=args.actor, name=args.name, kind=args.kind,
            capacity_horses=args.capacity_horses, plate=args.plate,
            base_cents=args.base_cents, per_km_cents=args.per_km_cents))
    if command == "list":
        return _result(transport.list_vehicles(
            store, page=_page(args), sort=args.sort,
            status=args.status, kind=args.kind))
    if command == "show":
        return _result(transport.get_vehicle(store, args.ref))
    if command in ("activate", "maintenance", "retire"):
        status = {"activate": "active", "maintenance": "maintenance",
                  "retire": "retired"}[command]
        return _result(transport.set_vehicle_status(
            store, actor=args.actor, ref=args.ref, status=status))
    if command == "rates":
        return _result(transport.set_vehicle_rates(
            store, actor=args.actor, ref=args.ref,
            base_cents=args.base_cents, per_km_cents=args.per_km_cents))
    raise ValidationError(f"unknown vehicle command: {command}")
