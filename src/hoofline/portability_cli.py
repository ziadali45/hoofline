"""CLI parsers for ``data`` (portability).

Global flags precede the subcommand: ``hoofline --db yard.db
--json data export --actor jo --kind yard --out yard.json``.
Text mirrors JSON exactly; mutations require ``--actor``.
Handlers: :mod:`hoofline.portability_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import portability
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import page_args as _page_args


def _bundle_parsers(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    export = commands.add_parser("export", help="export a JSON bundle")
    _actor(export)
    export.add_argument("--kind", required=True, choices=portability.KINDS)
    export.add_argument("--out", required=True, help="output bundle path")
    export.add_argument("--at", help="ISO datetime with timezone")
    verify = commands.add_parser("verify-bundle", help="verify bundle checksums")
    verify.add_argument("path")
    imp = commands.add_parser("import-bundle", help="import a JSON bundle")
    _actor(imp)
    imp.add_argument("path")
    imp.add_argument("--dry-run", action="store_true", help="preview only")
    imp.add_argument("--on-conflict", choices=("skip", "fail"), default="skip")
    imp.add_argument("--at", help="ISO datetime with timezone")
    for noun, label in (("owners", "owners"), ("horses", "horses")):
        csv_imp = commands.add_parser(f"import-{noun}", help=f"import {label} CSV")
        _actor(csv_imp)
        csv_imp.add_argument("path")
        csv_imp.add_argument("--dry-run", action="store_true", help="preview only")
        csv_imp.add_argument("--at", help="ISO datetime with timezone")
    bundles = commands.add_parser("bundles", help="list recorded bundles")
    bundles.add_argument("--kind", choices=portability.KINDS)
    _page_args(bundles, "created_at")
    commands.add_parser("bundle", help="show one bundle").add_argument("ref")
    imports = commands.add_parser("imports", help="list import runs")
    imports.add_argument("--source", choices=portability.IMPORT_SOURCES)
    imports.add_argument("--status", choices=portability.IMPORT_STATUSES)
    _page_args(imports, "created_at")
    commands.add_parser("import", help="show one import run").add_argument("ref")


def _backup_parsers(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    backup = commands.add_parser("backup", help="back up the database")
    _actor(backup)
    backup.add_argument("--out", required=True, help="output backup path")
    backup.add_argument("--at", help="ISO datetime with timezone")
    verify = commands.add_parser("verify-backup", help="verify a backup file")
    verify.add_argument("path")
    restore = commands.add_parser("restore", help="restore a backup to a target")
    _actor(restore)
    restore.add_argument("path", help="backup file to restore")
    restore.add_argument("--to", required=True, help="target database path")
    restore.add_argument("--force", action="store_true",
                         help="overwrite an existing target")
    restore.add_argument("--at", help="ISO datetime with timezone")
    backups = commands.add_parser("backups", help="list backup records")
    backups.add_argument("--kind", choices=portability.BACKUP_KINDS)
    backups.add_argument("--status", choices=portability.BACKUP_STATUSES)
    _page_args(backups, "created_at")
    commands.add_parser("backup-record", help="show one backup record").add_argument("ref")


def _search_parsers(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    rebuild = commands.add_parser("search-rebuild", help="rebuild the search index")
    _actor(rebuild)
    rebuild.add_argument("--at", help="ISO datetime with timezone")
    search = commands.add_parser("search", help="search owners and horses")
    search.add_argument("query")
    search.add_argument("--type", choices=portability.ENTITY_TYPES)
    _page_args(search, "title")
    commands.add_parser("metrics", help="aggregate portability metrics")


def add_portability_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register the ``data`` parser tree."""
    parser = sub.add_parser("data", help="export, import, backup, search")
    commands = parser.add_subparsers(dest="data_command", required=True)
    _bundle_parsers(commands)
    _backup_parsers(commands)
    _search_parsers(commands)
