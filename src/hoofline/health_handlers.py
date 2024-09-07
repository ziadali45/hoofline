"""Dispatch for pro/visit/vacc/worm/health-record CLI commands.

Text output mirrors the JSON payload field for field (shared
renderer with the feed CLI). Due/metrics ``--today`` defaults to
the current UTC date only at this CLI edge, and the payload echoes
the date used, so nothing is silently assumed in the service layer.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from hoofline import health_records as health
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


def _today(args: argparse.Namespace) -> str:
    if args.today is not None:
        return str(args.today)
    return datetime.now(timezone.utc).date().isoformat()


def _open_store(args: argparse.Namespace) -> Store:
    config = from_env(db_override=args.db)
    configure_logging(config.log_level)
    bind_context(command=args.command)
    store = Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms).open()
    apply_migrations(store)
    return store
