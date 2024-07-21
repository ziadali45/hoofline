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
