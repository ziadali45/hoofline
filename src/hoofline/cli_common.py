"""Shared CLI plumbing: actor/page arguments and result rendering.

Every domain CLI module used to define its own copies of these
helpers; they live here once so flag spelling, help text, and the
text rendering of a payload can never drift between commands.
Text output mirrors the JSON payload field for field; quantities
stay x100 integers and money stays USD cents in both renderings.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from hoofline.config import from_env
from hoofline.errors import ValidationError
from hoofline.observability import configure_runtime
from hoofline.records import Page
from hoofline.schema import apply_migrations
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def open_store(args: argparse.Namespace) -> Store:
    """Configured, migrated store for one CLI invocation."""
    config = from_env(db_override=args.db)
    configure_runtime(
        log_level=config.log_level, sentry_dsn=config.sentry_dsn, command=args.command
    )
    store = Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms).open()
    try:
        apply_migrations(store)
    except BaseException:
        store.close()
        raise
    return store


def actor_arg(parser: argparse.ArgumentParser) -> None:
    """Every mutation names its actor; the flag is always required."""
    parser.add_argument("--actor", required=True, help="who is performing this")


def ref_command(
    sub: argparse._SubParsersAction,
    name: str,
    help_text: str,  # type: ignore[type-arg]
    *,
    actor: bool = False,
) -> argparse.ArgumentParser:
    """One subcommand taking a positional ``ref`` (and maybe actor)."""
    parser: argparse.ArgumentParser = sub.add_parser(name, help=help_text)
    if actor:
        actor_arg(parser)
    parser.add_argument("ref")
    return parser


def sub_commands(
    commands: argparse._SubParsersAction,
    name: str,  # type: ignore[type-arg]
    help_text: str,
) -> argparse._SubParsersAction:  # type: ignore[type-arg]
    """A named command group with its own required subcommands."""
    parser = commands.add_parser(name, help=help_text)
    sub: argparse._SubParsersAction = parser.add_subparsers(  # type: ignore[type-arg]
        dest=f"{name}_command", required=True
    )
    return sub


def reason_command(
    sub: argparse._SubParsersAction,
    name: str,  # type: ignore[type-arg]
    help_text: str,
) -> argparse.ArgumentParser:
    """An actor+ref command carrying a required ``--reason``."""
    parser = ref_command(sub, name, help_text, actor=True)
    parser.add_argument("--reason", required=True)
    return parser


def listing_command(
    sub: argparse._SubParsersAction,
    help_text: str,  # type: ignore[type-arg]
    sort: str,
) -> argparse.ArgumentParser:
    """A list subcommand with bounded paging, spelled once."""
    parser: argparse.ArgumentParser = sub.add_parser("list", help=help_text)
    page_args(parser, sort)
    return parser


def page_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    """Bounded list paging: limit/offset/sort, validated downstream."""
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def period_args(
    parser: argparse.ArgumentParser, start: str = "period_start", end: str = "period_end"
) -> None:
    """Required ``--from``/``--to`` yard dates (end exclusive where noted)."""
    parser.add_argument("--from", dest=start, required=True, help="YYYY-MM-DD")
    parser.add_argument("--to", dest=end, required=True, help="YYYY-MM-DD")


def page_of(args: argparse.Namespace) -> Page:
    """The validated :class:`Page` a list handler was invoked with."""
    return Page(limit=args.limit, offset=args.offset)


# Access handlers spell the same helper ``page_from_args``.
page_from_args = page_of


def today_from_args(args: argparse.Namespace) -> str:
    """The ``--today`` override, or today's UTC date."""
    return str(args.today or datetime.now(timezone.utc).date().isoformat())


def render(payload: dict[str, object], indent: int = 0) -> str:
    """Render a payload as indented ``key: value`` text lines."""
    lines: list[str] = []
    pad = "  " * indent
    for key, value in payload.items():
        if isinstance(value, dict):
            lines.append(f"{pad}{key}:")
            lines.append(render(value, indent + 1))
        elif isinstance(value, list):
            lines.append(f"{pad}{key}:")
            for entry in value:
                if isinstance(entry, dict):
                    lines.append(render(entry, indent + 1))
                else:
                    lines.append(f"{pad}  {entry}")
        else:
            lines.append(f"{pad}{key}: {value}")
    return "\n".join(lines)


def result(payload: dict[str, object]) -> Result:
    """A successful handler result: payload, its text mirror, exit 0."""
    return payload, render(payload), 0


def unknown_command(entity: str, command: str) -> ValidationError:
    """The typed error every handler raises for an unmapped verb."""
    return ValidationError(f"unknown {entity} command: {command}")


Moves = dict[str, Callable[[], dict[str, object]]]


def dispatch_moves(command: str, moves: Moves, entity: str) -> Result:
    """Run one mapped mutation command or raise a typed error."""
    action = moves.get(command)
    if action is None:
        raise unknown_command(entity, command)
    return result(action())


def _compact_value(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, list):
        return ",".join(str(item) for item in value) or "-"
    if isinstance(value, dict):
        return " ".join(f"{key}={_compact_value(item)}" for key, item in value.items())
    return str(value)


def render_compact(payload: dict[str, object]) -> str:
    """One-line-per-item text rendering of exactly the JSON fields."""
    items = payload.get("items")
    if isinstance(items, list):
        lines = [
            " ".join(f"{key}={_compact_value(value)}" for key, value in item.items())
            if isinstance(item, dict)
            else str(item)
            for item in items
        ]
        lines.append(
            f"total={payload.get('total')} limit={payload.get('limit')}"
            f" offset={payload.get('offset')} has_more={payload.get('has_more')}"
        )
        return "\n".join(lines)
    return "\n".join(f"{key}: {_compact_value(value)}" for key, value in payload.items())


@contextmanager
def migrated_store(args: argparse.Namespace) -> Iterator[Store]:
    """Configured, migrated store for one domain CLI invocation."""
    store = open_store(args)
    try:
        yield store
    finally:
        store.close()
