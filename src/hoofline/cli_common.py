"""Shared CLI plumbing: actor/page arguments and result rendering.

Every domain CLI module used to define its own copies of these
helpers; they live here once so flag spelling, help text, and the
text rendering of a payload can never drift between commands.
Text output mirrors the JSON payload field for field.
"""

from __future__ import annotations

import argparse

from hoofline.records import Page

Result = tuple[dict[str, object], str, int]


def actor_arg(parser: argparse.ArgumentParser) -> None:
    """Every mutation names its actor; the flag is always required."""
    parser.add_argument("--actor", required=True, help="who is performing this")


def page_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    """Bounded list paging: limit/offset/sort, validated downstream."""
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def page_of(args: argparse.Namespace) -> Page:
    """The validated :class:`Page` a list handler was invoked with."""
    return Page(limit=args.limit, offset=args.offset)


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
