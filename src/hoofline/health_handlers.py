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


def _handle_pro(store: Store, args: argparse.Namespace) -> Result:
    command = args.pro_command
    if command == "add":
        return _result(health.add_professional(
            store, actor=args.actor, kind=args.kind, name=args.name,
            practice=args.practice, phone=args.phone, email=args.email))
    if command == "show":
        return _result(health.get_professional(store, args.ref))
    if command == "list":
        return _result(health.list_professionals(
            store, page=_page(args), sort=args.sort,
            kind=args.kind, status=args.status))
    if command == "update":
        return _result(health.update_professional(
            store, actor=args.actor, ref=args.ref, name=args.name,
            practice=args.practice, phone=args.phone, email=args.email))
    if command == "archive":
        return _result(health.archive_professional(
            store, actor=args.actor, ref=args.ref))
    raise ValidationError(f"unknown pro command: {command}")


def _handle_visit(store: Store, args: argparse.Namespace) -> Result:
    command = args.visit_command
    if command == "schedule":
        return _result(health.schedule_visit(
            store, actor=args.actor, horse_id=args.horse_id,
            professional_ref=args.professional, scheduled_at=args.scheduled_at,
            duration_min=args.duration_min, kind=args.kind))
    if command == "confirm":
        return _result(health.confirm_visit(store, actor=args.actor, ref=args.ref))
    if command == "complete":
        return _result(health.complete_visit(
            store, actor=args.actor, ref=args.ref, findings=args.findings,
            cost_cents=args.cost_cents, completed_at=args.completed_at,
            interval_days=args.interval_days, next_due_on=args.next_due_on,
            bill=args.bill, bill_owner_id=args.bill_owner_id))
    if command == "cancel":
        return _result(health.cancel_visit(
            store, actor=args.actor, ref=args.ref, reason=args.reason))
    if command == "no-show":
        return _result(health.no_show_visit(store, actor=args.actor, ref=args.ref))
    if command == "reschedule":
        return _result(health.reschedule_visit(
            store, actor=args.actor, ref=args.ref,
            scheduled_at=args.scheduled_at, duration_min=args.duration_min,
            reason=args.reason))
    if command == "show":
        return _result(health.get_visit(store, args.ref))
    if command == "list":
        return _result(health.list_visits(
            store, page=_page(args), sort=args.sort, horse_id=args.horse_id,
            professional_ref=args.professional, status=args.status, kind=args.kind))
    raise ValidationError(f"unknown visit command: {command}")


def _handle_programme(store: Store, args: argparse.Namespace, name: str) -> Result:
    """Shared vacc/worm dispatch; ``name`` selects the wrapper set."""
    command = getattr(args, f"{name}_command")
    label = "vaccine" if name == "vacc" else "product"
    if command == "programme":
        return _handle_programme_admin(store, args, name, label)
    if command == "record":
        if name == "vacc":
            return _result(health.record_vaccination(
                store, actor=args.actor, horse_id=args.horse_id,
                vaccine=args.vaccine, given_on=args.given_on,
                batch=args.batch, given_by=args.given_by))
        return _result(health.record_worming(
            store, actor=args.actor, horse_id=args.horse_id,
            product=args.product, given_on=args.given_on,
            dose_mg=args.dose_mg, weight_kg_x10=args.weight_kg_x10))
    if command == "due":
        due = health.vacc_due if name == "vacc" else health.worm_due
        items = due(store, today=_today(args), window_days=args.window_days,
                    horse_id=args.horse_id)
        return _result({
            "today": _today(args), "window_days": args.window_days,
            "items": items, "total": len(items),
            "overdue": sum(1 for item in items if item["overdue"]),
        })
    if command == "records":
        listing = health.list_vacc_records if name == "vacc" else health.list_worm_records
        return _result(listing(
            store, page=_page(args), sort=args.sort, horse_id=args.horse_id))
    raise ValidationError(f"unknown {name} command: {command}")


def _handle_programme_admin(
    store: Store, args: argparse.Namespace, name: str, label: str
) -> Result:
    command = args.programme_command
    if command == "set":
        setter = health.set_vacc_programme if name == "vacc" else health.set_worm_programme
        return _result(setter(
            store, actor=args.actor, horse_id=args.horse_id,
            **{label: getattr(args, label)},
            interval_days=args.interval_days, last_on=args.last_on,
            next_due_on=args.next_due_on))
    if command == "list":
        listing = (
            health.list_vacc_programmes if name == "vacc"
            else health.list_worm_programmes
        )
        return _result(listing(
            store, page=_page(args), sort=args.sort,
            horse_id=args.horse_id, status=args.status))
    if command == "archive":
        archiver = (
            health.archive_vacc_programme if name == "vacc"
            else health.archive_worm_programme
        )
        return _result(archiver(
            store, actor=args.actor, horse_id=args.horse_id,
            **{label: getattr(args, label)}))
    raise ValidationError(f"unknown programme command: {command}")


def _handle_health_records(store: Store, args: argparse.Namespace) -> Result:
    command = args.health_command
    if command == "event":
        if args.event_command == "add":
            return _result(health.add_event(
                store, actor=args.actor, horse_id=args.horse_id, kind=args.kind,
                detail=args.detail, severity=args.severity, at=args.at,
                visit_ref=args.visit))
        if args.event_command == "list":
            return _result(health.list_events(
                store, page=_page(args), sort=args.sort, horse_id=args.horse_id,
                kind=args.kind, min_severity=args.min_severity))
        raise ValidationError(f"unknown event command: {args.event_command}")
    if command == "due":
        return _result(health.health_due(
            store, today=_today(args), window_days=args.window_days,
            horse_id=args.horse_id))
    if command == "metrics":
        return _result(health.health_metrics(store, today=_today(args)))
    raise ValidationError(f"unknown health command: {command}")


def handle_health_command(args: argparse.Namespace) -> Result:
    """Dispatch pro/visit/vacc/worm and health-record subcommands."""
    store = _open_store(args)
    try:
        if args.command == "pro":
            return _handle_pro(store, args)
        if args.command == "visit":
            return _handle_visit(store, args)
        if args.command in ("vacc", "worm"):
            return _handle_programme(store, args, args.command)
        if args.command == "health":
            return _handle_health_records(store, args)
        raise ValidationError(f"unknown health command: {args.command}")
    finally:
        store.close()
