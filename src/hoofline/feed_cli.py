"""CLI for feed/hay/bedding stock (``stock``) and feed plans (``feed``).

Global flags precede the subcommand, matching the foundation CLI:
``hoofline --db yard.db --json stock item list``. Text output mirrors
the JSON fields exactly (same keys, same values); quantities stay in
x100 integers and money in USD cents in both renderings, so nothing
is rounded differently for humans. Mutations require ``--actor``.
"""

from __future__ import annotations

import argparse

from hoofline import feed
from hoofline.config import from_env
from hoofline.errors import ValidationError
from hoofline.observability import bind_context, configure_logging
from hoofline.records import Page
from hoofline.schema import apply_migrations
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def _page_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def _render(payload: dict[str, object], indent: int = 0) -> str:
    lines: list[str] = []
    pad = "  " * indent
    for key, value in payload.items():
        if isinstance(value, dict):
            lines.append(f"{pad}{key}:")
            lines.append(_render(value, indent + 1))
        elif isinstance(value, list):
            lines.append(f"{pad}{key}:")
            for entry in value:
                if isinstance(entry, dict):
                    lines.append(_render(entry, indent + 1))
                else:
                    lines.append(f"{pad}  {entry}")
        else:
            lines.append(f"{pad}{key}: {value}")
    return "\n".join(lines)


def _result(payload: dict[str, object]) -> Result:
    return payload, _render(payload), 0
