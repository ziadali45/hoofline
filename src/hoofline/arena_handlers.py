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
