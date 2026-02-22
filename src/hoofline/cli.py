"""Command-line interface: global flags, subcommands, exit codes.

Global flags come before the subcommand: ``hoofline --db yard.db
--json health``. Stdout carries command output only; logs and errors
go to stderr. Mutating commands require ``--actor``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable

from hoofline import __version__
from hoofline.access_cli import add_access_commands
from hoofline.access_guard import permission_for
from hoofline.access_handlers import handle_access_command
from hoofline.access_permissions import require_permission, seed_permissions
from hoofline.arena_cli import add_arena_commands
from hoofline.arena_handlers import handle_arena_command
from hoofline.billing_cli import BILLING_COMMANDS, register_billing_commands
from hoofline.billing_handlers import run_billing_command
from hoofline.cli_common import Result
from hoofline.cli_horses import register_horse_commands, run_horse_command
from hoofline.cli_owners import add_owner_commands, handle_owner
from hoofline.competitions_cli import add_competition_commands
from hoofline.competitions_handlers import handle_competition_command
from hoofline.config import Config, from_env
from hoofline.error_tracking import capture_exception
from hoofline.errors import HooflineError, StorageError
from hoofline.facility_cli import add_facility_commands
from hoofline.facility_handlers import handle_facility_command
from hoofline.feed_cli import add_feed_commands, handle_feed_command
from hoofline.health_cli import add_health_commands, add_health_subcommands
from hoofline.health_handlers import handle_health_command
from hoofline.insurance_cli import add_insurance_commands
from hoofline.insurance_handlers import handle_insurance_command
from hoofline.lessons_cli import add_lesson_commands
from hoofline.lessons_handlers import handle_lesson_command
from hoofline.livery_cli import add_contract_commands
from hoofline.livery_handlers import run_contract_command
from hoofline.metrics import render_prometheus
from hoofline.notify_cli import add_notify_commands
from hoofline.notify_handlers import handle_notify_command
from hoofline.observability import (
    bind_context,
    clear_context,
    configure_runtime,
    health_report,
    log_event,
    metric_counters,
)
from hoofline.portability_cli import add_portability_commands
from hoofline.portability_handlers import handle_portability_command
from hoofline.portal_cli import add_portal_commands
from hoofline.portal_handlers import handle_portal_command
from hoofline.records import utc_now_iso
from hoofline.reports_cli import add_report_commands
from hoofline.reports_handlers import handle_report_command
from hoofline.rotas_cli import add_rota_commands
from hoofline.rotas_handlers import handle_rota_command
from hoofline.schema import SCHEMA_VERSION, apply_migrations, current_version
from hoofline.store import Store, append_audit
from hoofline.transport_cli import add_transport_commands
from hoofline.transport_handlers import handle_transport_command
from hoofline.validation import require_actor
from hoofline.yard_cli import YARD_COMMANDS, register_yard_commands, run_yard_command


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hoofline", description=__doc__)
    parser.add_argument("--db", help="database path (or HOOFLINE_DB)")
    parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="create or migrate the yard database")
    init.add_argument("--actor", required=True, help="who is initializing the yard")
    health = sub.add_parser("health", help="system health, or health event/due/metrics records")
    add_health_subcommands(health)
    sub.add_parser("healthcheck", help="exit 0 only when health is fully ok")
    sub.add_parser("metrics", help="export counters in Prometheus text format")
    sub.add_parser("version", help="print the Hoofline version")
    add_owner_commands(sub)
    register_horse_commands(sub)
    register_yard_commands(sub)
    add_feed_commands(sub)
    add_contract_commands(sub)
    register_billing_commands(sub)
    add_health_commands(sub)
    add_lesson_commands(sub)
    add_arena_commands(sub)
    add_rota_commands(sub)
    add_transport_commands(sub)
    add_competition_commands(sub)
    add_notify_commands(sub)
    add_access_commands(sub)
    add_report_commands(sub)
    add_portal_commands(sub)
    add_portability_commands(sub)
    add_facility_commands(sub)
    add_insurance_commands(sub)
    return parser


def _emit(payload: dict[str, object], *, as_json: bool, text: str) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(text)


def _configured_store(args: argparse.Namespace, command: str) -> tuple[Config, Store]:
    config = from_env(db_override=args.db)
    configure_runtime(log_level=config.log_level, sentry_dsn=config.sentry_dsn, command=command)
    return config, Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms)


def _cmd_init(args: argparse.Namespace) -> Result:
    actor = require_actor(args.actor)
    config, store = _configured_store(args, "init")
    bind_context(actor=actor)
    with store:
        applied = apply_migrations(store)
        stamp = utc_now_iso()
        with store.transaction() as conn:
            conn.execute(
                "INSERT INTO settings (key, value, updated_at, updated_by) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
                " updated_at=excluded.updated_at, updated_by=excluded.updated_by",
                ("yard_name", config.yard_name, stamp, actor),
            )
            append_audit(
                conn,
                actor=actor,
                action="yard.init",
                entity_type="yard",
                entity_id="settings",
                detail={"applied": applied},
                at=stamp,
            )
        version = current_version(store)
    log_event("yard_initialized", database=str(config.db_path), applied=applied)
    payload: dict[str, object] = {
        "ok": True,
        "database": str(config.db_path),
        "yard_name": config.yard_name,
        "schema_version": version,
        "migrations_applied": applied,
    }
    text = f"initialized {config.db_path} (schema {version}, yard: {config.yard_name})"
    return payload, text, 0


def _cmd_health(args: argparse.Namespace, *, strict: bool) -> Result:
    if not strict and getattr(args, "health_command", None):
        return handle_health_command(args)
    _, store = _configured_store(args, "healthcheck" if strict else "health")
    with store:
        report = health_report(store)
    checks = report["checks"]
    lines = [f"health: {'ok' if report['ok'] else 'NOT OK'} (version {__version__})"]
    if isinstance(checks, list):
        lines += [f"  {c['name']}: {c['status']} - {c['detail']}" for c in checks]
    exit_code = 0 if report["ok"] or not strict else 6
    return report, "\n".join(lines), exit_code


def _cmd_metrics(args: argparse.Namespace) -> Result:
    _, store = _configured_store(args, "metrics")
    with store:
        counters = metric_counters(store)
    payload: dict[str, object] = {"counters": counters}
    return payload, render_prometheus(counters).rstrip("\n"), 0


def _cmd_horse(args: argparse.Namespace) -> Result:
    _, store = _configured_store(args, "horse")
    if getattr(args, "actor", None):
        bind_context(actor=args.actor)
    with store:
        apply_migrations(store)
        return run_horse_command(store, args)


def _cmd_version() -> Result:
    return {"version": __version__}, f"hoofline {__version__}", 0


def _cmd_owner(args: argparse.Namespace) -> Result:
    _, store = _configured_store(args, f"owner.{args.owner_command}")
    with store:
        if current_version(store) < SCHEMA_VERSION:
            raise StorageError("database schema is behind; run init first")
        result = handle_owner(args, store)
    log_event("owner_command", owner_command=args.owner_command)
    return result


def _cmd_domain(
    args: argparse.Namespace, runner: Callable[[Store, argparse.Namespace], Result]
) -> Result:
    """Domain commands; migrations apply idempotently first."""
    _, store = _configured_store(args, args.command)
    actor = getattr(args, "actor", None)
    if actor:
        bind_context(actor=actor)
    with store:
        apply_migrations(store)
        return runner(store, args)


def _cmd_contract(args: argparse.Namespace) -> Result:
    """Livery contract commands; migrations apply idempotently first."""
    _, store = _configured_store(args, "contract")
    actor = getattr(args, "actor", None)
    if actor:
        bind_context(actor=actor)
    with store:
        apply_migrations(store)
        return run_contract_command(store, args)


def _enforce_permission(args: argparse.Namespace) -> None:
    """Guard mutating commands once access tables exist (see guard docs)."""
    actor = getattr(args, "actor", None)
    if not actor or args.command == "init":
        return
    subcommands = tuple(
        str(value)
        for key, value in vars(args).items()
        if key.endswith("_command") or key == "horse_action"
    )
    code = permission_for(args.command, subcommands)
    if args.command == "report" and getattr(args, "save", False):
        code = "report.snapshot"
    if code is None:
        return
    config = from_env(db_override=args.db)
    if not config.db_path.exists():
        return  # handler reports the missing/uninitialized database
    with Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms) as store:
        if current_version(store) >= 84:
            seeded = store.query_one("SELECT COUNT(*) AS n FROM permissions")
            if seeded is not None and int(str(seeded["n"])) == 0:
                seed_permissions(store, actor=actor)
            require_permission(store, actor=actor, code=code)


def main(argv: list[str] | None = None) -> int:
    """Entry point; returns the process exit code (never raises)."""
    args = build_parser().parse_args(argv)
    handlers: dict[str, Callable[[], Result]] = {
        "init": lambda: _cmd_init(args),
        "health": lambda: _cmd_health(args, strict=False),
        "healthcheck": lambda: _cmd_health(args, strict=True),
        "metrics": lambda: _cmd_metrics(args),
        "version": _cmd_version,
        "owner": lambda: _cmd_owner(args),
        "horse": lambda: _cmd_horse(args),
        **{name: (lambda: _cmd_domain(args, run_yard_command)) for name in YARD_COMMANDS},
        **{name: (lambda: _cmd_domain(args, run_billing_command)) for name in BILLING_COMMANDS},
        "stock": lambda: handle_feed_command(args),
        "feed": lambda: handle_feed_command(args),
        "contract": lambda: _cmd_contract(args),
        "pro": lambda: handle_health_command(args),
        "visit": lambda: handle_health_command(args),
        "vacc": lambda: handle_health_command(args),
        "worm": lambda: handle_health_command(args),
        "instructor": lambda: handle_lesson_command(args),
        "lesson": lambda: handle_lesson_command(args),
        "arena": lambda: handle_arena_command(args),
        **{
            name: (lambda: handle_competition_command(args))
            for name in ("competition", "class", "entry", "result")
        },
        "staff": lambda: handle_rota_command(args),
        "shift": lambda: handle_rota_command(args),
        "rota": lambda: handle_rota_command(args),
        "leave": lambda: handle_rota_command(args),
        "vehicle": lambda: handle_transport_command(args),
        "hire-box": lambda: handle_transport_command(args),
        "transport": lambda: handle_transport_command(args),
        "notify": lambda: handle_notify_command(args),
        "digest": lambda: handle_notify_command(args),
        **{
            name: (lambda: handle_access_command(args))
            for name in ("user", "perm", "dq", "audit")
        },
        "report": lambda: handle_report_command(args),
        "portal": lambda: handle_portal_command(args),
        "data": lambda: handle_portability_command(args),
        "facility": lambda: handle_facility_command(args),
        "insurance": lambda: handle_insurance_command(args),
    }
    try:
        _enforce_permission(args)
        handler = handlers.get(args.command)
        if handler is None:  # argparse restricts choices; guards future edits
            raise HooflineError(f"unknown command: {args.command}")
        payload, text, code = handler()
    except HooflineError as err:
        if args.json:
            print(json.dumps(err.to_dict(), sort_keys=True), file=sys.stderr)
        else:
            detail = f" ({err.detail})" if err.detail else ""
            print(f"error [{err.code}]: {err.message}{detail}", file=sys.stderr)
        return err.exit_code
    except BrokenPipeError:
        return 1
    except Exception as exc:  # unexpected: report, then keep the traceback
        capture_exception(exc)
        raise
    finally:
        clear_context()
    _emit(payload, as_json=args.json, text=text)
    return code
