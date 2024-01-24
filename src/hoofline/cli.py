"""Command-line interface: global flags, subcommands, exit codes.

Global flags come before the subcommand: ``hoofline --db yard.db
--json health``. Stdout carries command output only; logs and errors
go to stderr. Mutating commands require ``--actor``.
"""

from __future__ import annotations

import argparse
import json
import sys

from hoofline import __version__
from hoofline.config import from_env
from hoofline.errors import HooflineError
from hoofline.health import health_report
from hoofline.observability import bind_context, clear_context, configure_logging, log_event
from hoofline.schema import apply_migrations, current_version
from hoofline.store import Store
from hoofline.validation import require_actor


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hoofline", description=__doc__)
    parser.add_argument("--db", help="database path (or HOOFLINE_DB)")
    parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="create or migrate the yard database")
    init.add_argument("--actor", required=True, help="who is initializing the yard")
    sub.add_parser("health", help="report database, schema, and disk health")
    sub.add_parser("healthcheck", help="exit 0 only when health is fully ok")
    sub.add_parser("version", help="print the Hoofline version")
    return parser


def _emit(payload: dict[str, object], *, as_json: bool, text: str) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(text)
