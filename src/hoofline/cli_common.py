"""Shared CLI plumbing: text rendering, paging, actor flags.

Text output mirrors JSON fields exactly (same keys, same values);
quantities stay x100 integers and money stays USD cents in both
renderings, so nothing rounds differently for humans. Domain CLI
modules import these instead of re-defining them.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from hoofline.records import Page

Result = tuple[dict[str, object], str, int]


def render(payload: dict[str, object], indent: int = 0) -> str:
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
    return payload, render(payload), 0


def page_from_args(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def today_from_args(args: argparse.Namespace) -> str:
    return str(args.today or datetime.now(timezone.utc).date().isoformat())


def actor_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def page_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)
