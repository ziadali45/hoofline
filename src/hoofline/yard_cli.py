"""Argparse wiring and text rendering for yard commands.

Commands: ``box``, ``paddock``, ``turnout`` (with nested ``group``),
and ``yard`` reports. Global ``--db``/``--json`` come before the
command, as with the foundation commands. Every mutation requires
``--actor``; every list takes ``--limit/--offset/--sort``.
"""

from __future__ import annotations

import argparse

from hoofline.boxes import BOX_KINDS, BOX_STATUSES
from hoofline.errors import HooflineError
from hoofline.paddocks import PADDOCK_STATUSES, PADDOCK_SURFACES
from hoofline.records import DEFAULT_PAGE_SIZE
from hoofline.store import Store
from hoofline.turnout import GROUP_STATUSES
from hoofline.turnout_sessions import SESSION_STATUSES
from hoofline.yard_handlers import (
    BOX_HANDLERS,
    GROUP_HANDLERS,
    PADDOCK_HANDLERS,
    SESSION_HANDLERS,
    YARD_HANDLERS,
    Handler,
)

YARD_COMMANDS = ("box", "paddock", "turnout", "yard")


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is making this change")


def _list_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=DEFAULT_PAGE_SIZE)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)
