"""Dispatch for ``data`` CLI commands."""

from __future__ import annotations

import argparse
from pathlib import Path

from hoofline import portability
from hoofline.cli_common import Result, migrated_store
from hoofline.cli_common import page_of as _page
from hoofline.cli_common import result as _result
from hoofline.errors import ValidationError
from hoofline.store import Store


def _handle_bundles(store: Store, args: argparse.Namespace) -> Result | None:
    command = args.data_command
    if command == "export":
        return _result(
            portability.export_bundle(
                store, actor=args.actor, kind=args.kind, out_path=Path(args.out), at=args.at
            )
        )
    if command == "verify-bundle":
        return _result(portability.verify_bundle(Path(args.path)))
    if command == "import-bundle":
        return _result(
            portability.import_bundle(
                store,
                actor=args.actor,
                path=Path(args.path),
                dry_run=args.dry_run,
                on_conflict=args.on_conflict,
                at=args.at,
            )
        )
    if command == "import-owners":
        return _result(
            portability.import_owners_csv(
                store, actor=args.actor, path=Path(args.path), dry_run=args.dry_run, at=args.at
            )
        )
    if command == "import-horses":
        return _result(
            portability.import_horses_csv(
                store, actor=args.actor, path=Path(args.path), dry_run=args.dry_run, at=args.at
            )
        )
    if command == "bundles":
        return _result(
            portability.list_bundles(store, page=_page(args), sort=args.sort, kind=args.kind)
        )
    if command == "bundle":
        return _result(portability.get_bundle(store, args.ref))
    if command == "imports":
        return _result(
            portability.list_imports(
                store, page=_page(args), sort=args.sort, source=args.source, status=args.status
            )
        )
    if command == "import":
        return _result(portability.get_import(store, args.ref))
    return None


def _handle_backup_search(store: Store, args: argparse.Namespace) -> Result | None:
    command = args.data_command
    if command == "backup":
        return _result(
            portability.create_backup(store, actor=args.actor, out_path=Path(args.out), at=args.at)
        )
    if command == "verify-backup":
        return _result(portability.verify_backup(Path(args.path)))
    if command == "restore":
        return _result(
            portability.restore_backup(
                store,
                actor=args.actor,
                backup_path=Path(args.path),
                target_path=Path(args.to),
                force=args.force,
                at=args.at,
            )
        )
    if command == "backups":
        return _result(
            portability.list_backups(
                store, page=_page(args), sort=args.sort, kind=args.kind, status=args.status
            )
        )
    if command == "backup-record":
        return _result(portability.get_backup(store, args.ref))
    if command == "search-rebuild":
        return _result(portability.rebuild_search_index(store, actor=args.actor, at=args.at))
    if command == "search":
        return _result(
            portability.search_index(
                store, args.query, entity_type=args.type, page=_page(args), sort=args.sort
            )
        )
    if command == "metrics":
        return _result(portability.portability_metrics(store))
    return None


def handle_portability_command(args: argparse.Namespace) -> Result:
    """Dispatch one ``data`` invocation."""
    with migrated_store(args) as store:
        result = _handle_bundles(store, args) or _handle_backup_search(store, args)
        if result is None:
            raise ValidationError(f"unknown data command: {args.data_command}")
        return result
