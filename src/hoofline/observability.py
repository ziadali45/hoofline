"""Observability: structured logging, metrics, and health checks.

Logs are JSON lines to stderr (stdout belongs to command output),
metrics summarize one short-lived CLI invocation, and health checks
report named statuses instead of raising so every problem shows.
"""

from __future__ import annotations

import logging
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any, TextIO, cast

import structlog

from hoofline import __version__
from hoofline.access_report import access_health, access_metrics
from hoofline.arena_report import arena_health, arena_metrics
from hoofline.billing_report import billing_health
from hoofline.competition_report import competition_health, competition_metrics
from hoofline.error_tracking import init_error_tracking
from hoofline.feed import stock_metrics
from hoofline.health_metrics import health_check, health_metrics
from hoofline.horse_queries import horse_health
from hoofline.lesson_report import lesson_health, lesson_metrics
from hoofline.livery_report import livery_health, livery_metrics, livery_tables_present
from hoofline.metrics import Metrics, flatten_counters
from hoofline.notify_report import notification_health, notification_metrics
from hoofline.portability_report import portability_health, portability_metrics
from hoofline.portal_report import portal_health, portal_metrics
from hoofline.records import counts_by_status, utc_today
from hoofline.report_metrics import report_health, report_metrics
from hoofline.rota_report import rota_health, rota_metrics
from hoofline.schema import SCHEMA_VERSION, current_version
from hoofline.store import Store
from hoofline.transport_report import transport_health, transport_metrics
from hoofline.yard_report import yard_health, yard_metrics, yard_tables_present

__all__ = ["Metrics"]

_configured = False


class _StderrProxy:
    """Writes to whatever ``sys.stderr`` is at call time."""

    def write(self, message: str) -> None:
        sys.stderr.write(message)

    def flush(self) -> None:
        sys.stderr.flush()


def configure_logging(level: str = "INFO") -> None:
    """Configure structlog once; later calls only adjust the level."""
    global _configured
    numeric = getattr(logging, level.upper(), None)
    if not isinstance(numeric, int):
        raise ValueError(f"unknown log level: {level}")
    logging.basicConfig(level=numeric, stream=sys.stderr, format="%(message)s")
    if _configured:
        logging.getLogger().setLevel(numeric)
        return
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric),
        logger_factory=structlog.PrintLoggerFactory(file=cast(TextIO, _StderrProxy())),
        cache_logger_on_first_use=True,
    )
    _configured = True


def get_logger(name: str = "hoofline") -> Any:
    """Return a bound structlog logger for ``name``."""
    return structlog.get_logger(name)


# Bound context (actor, command) rides on every later log line;
# clear it between CLI invocations.
bind_context = structlog.contextvars.bind_contextvars
clear_context = structlog.contextvars.clear_contextvars


def configure_runtime(*, log_level: str, sentry_dsn: str | None, command: str) -> None:
    """One runtime setup for every CLI entry: logging, tracking, context."""
    configure_logging(log_level)
    init_error_tracking(sentry_dsn)
    bind_context(command=command)


def log_event(event: str, *, level: str = "info", **fields: object) -> None:
    """Emit one structured event at ``level`` with extra fields."""
    logger = get_logger()
    method = getattr(logger, level.lower(), None)
    if method is None:
        raise ValueError(f"unknown log level: {level}")
    method(event, **fields)


MIN_FREE_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class Check:
    """One health check outcome: name, ok|warn|error, detail."""

    name: str
    status: str
    detail: str

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "status": self.status, "detail": self.detail}


def _run_check(name: str, check: Callable[[], Check]) -> Check:
    try:
        return check()
    except Exception as exc:
        return Check(name, "error", str(exc))


def check_database(store: Store) -> Check:
    row = store.query_one("PRAGMA integrity_check")
    fk = store.query("PRAGMA foreign_key_check")
    result = str(row["integrity_check"]) if row else "no result"
    if result != "ok":
        return Check("database", "error", f"integrity_check: {result}")
    if fk:
        return Check("database", "error", f"{len(fk)} foreign key violations")
    return Check("database", "ok", "integrity ok, foreign keys consistent")


def check_schema(store: Store) -> Check:
    applied, latest = current_version(store), SCHEMA_VERSION
    if applied == 0:
        return Check("schema", "error", "database not initialized; run init")
    if applied < latest:
        return Check("schema", "warn", f"schema at {applied}, latest is {latest}; run init")
    return Check("schema", "ok", f"schema version {applied}")


def check_owners(store: Store) -> Check:
    """Owner counts by status; missing table means init has not run."""
    if current_version(store) < 14:
        return Check("owners", "error", "owners table not migrated; run init")
    counts = counts_by_status(store, "owners")
    total = sum(counts.values())
    detail = f"{total} owners" + (
        " (" + ", ".join(f"{k}={counts[k]}" for k in sorted(counts)) + ")" if counts else ""
    )
    return Check("owners", "ok", detail)


def check_disk(store: Store) -> Check:
    free = shutil.disk_usage(store.path.parent).free
    if free < MIN_FREE_BYTES:
        return Check("disk", "warn", f"only {free} bytes free")
    return Check("disk", "ok", f"{free} bytes free")


def _check_from(name: str, result: dict[str, object]) -> Check:
    return Check(name, str(result["status"]), str(result["detail"]))


def check_horses(store: Store) -> Check:
    """Passport risk among expected/resident/away horses is a warning."""
    return _check_from("horses", horse_health(store))


def horse_metrics(store: Store) -> dict[str, object]:
    """Horse counters as a Metrics snapshot; empty before migration 15."""
    metrics = Metrics()
    counters = horse_health(store)["counters"]
    if isinstance(counters, dict):
        for name, count in counters.items():
            metrics.increment(str(name), int(str(count)))
    return metrics.snapshot()


def check_yard(store: Store) -> Check:
    """Yard invariants (boxes/paddocks/turnout) as a health check."""
    return _check_from("yard", yard_health(store))


def check_stock(store: Store) -> Check:
    """Feed stock: negative on-hand is an error, reorder is detail."""
    metrics = stock_metrics(store)
    negative = int(str(metrics["negative_on_hand_items"]))
    if negative:
        return Check("stock", "error", f"{negative} items with negative on-hand")
    detail = (
        f"{metrics['items_active']} active items, {metrics['reorder_count']} "
        f"at/below reorder level, value {metrics['on_hand_value_cents']} USD cents"
    )
    return Check("stock", "ok", detail)


def check_billing(store: Store) -> Check:
    """Billing: overdue money is a warning, outstanding is detail."""
    return _check_from("billing", billing_health(store))


def check_health_records(store: Store) -> Check:
    """Health records: overdue programmes are a warning."""
    return Check("health_records", *health_check(store))


def check_lessons(store: Store) -> Check:
    """Lessons: overlapping live lessons or over-capacity is an error."""
    return _check_from("lessons", lesson_health(store))


def check_arena(store: Store) -> Check:
    """Arena: overlapping live use or over-capacity is an error."""
    return _check_from("arena", arena_health(store))


def check_transport(store: Store) -> Check:
    """Transport: overlapping live bookings or over-capacity is an error."""
    return _check_from("transport", transport_health(store))


def check_competitions(store: Store) -> Check:
    """Competitions: capacity/placing/fee invariant breaks are errors."""
    return _check_from("competitions", competition_health(store))


def check_notifications(store: Store) -> Check:
    """Notifications: broken invariants error, dead messages warn."""
    return _check_from("notifications", notification_health(store))


def check_access(store: Store) -> Check:
    """Access: broken audit chain/no owner errors, open DQ warns."""
    return _check_from("access", access_health(store))


def check_portal(store: Store) -> Check:
    """Portal: broken invariants error, past-expiry tokens warn."""
    return _check_from("portal", portal_health(store))


def check_portability(store: Store) -> Check:
    """Portability: broken invariants error, stale search warns."""
    return _check_from("portability", portability_health(store))


def check_reports(store: Store) -> Check:
    """Reports: broken snapshot invariants error, failed runs warn."""
    return _check_from("reports", report_health(store))


def _safe_metrics(fn: Callable[[Store], dict[str, object]], store: Store) -> dict[str, object]:
    try:
        return fn(store)
    except Exception as exc:  # uninitialized database: schema check says so
        return {"error": str(exc)}


def check_rotas(store: Store) -> Check:
    """Rotas: overlapping live assignments or leave clashes error."""
    return _check_from("rotas", rota_health(store))


def check_livery(store: Store) -> Check:
    """Livery invariants (contracts/deposits) as a health check."""
    return _check_from("livery", livery_health(store))


def health_report(store: Store) -> dict[str, object]:
    """Aggregate all checks; ``ok`` only when every check passes."""
    named_checks: tuple[tuple[str, Callable[[Store], Check]], ...] = (
        ("database", check_database),
        ("schema", check_schema),
        ("owners", check_owners),
        ("horses", check_horses),
        ("disk", check_disk),
        ("yard", check_yard),
        ("stock", check_stock),
        ("livery", check_livery),
        ("billing", check_billing),
        ("health_records", check_health_records),
        ("lessons", check_lessons),
        ("arena", check_arena),
        ("rotas", check_rotas),
        ("transport", check_transport),
        ("competitions", check_competitions),
        ("notifications", check_notifications),
        ("access", check_access),
        ("reports", check_reports),
        ("portal", check_portal),
        ("portability", check_portability),
    )
    checks = [_run_check(name, partial(fn, store)) for name, fn in named_checks]
    yard = yard_health(store)
    yard_counters = yard_metrics(store)["counters"] if yard_tables_present(store) else {}
    horse = horse_metrics(store)
    horse_counters = horse["counters"] if isinstance(horse["counters"], dict) else {}
    counters = {**horse_counters, **(yard_counters if isinstance(yard_counters, dict) else {})}
    safe = {
        name: _safe_metrics(fn, store)
        for name, fn in (
            ("stock", stock_metrics),
            ("health_records", partial(health_metrics, today=utc_today())),
            ("lessons", lesson_metrics),
            ("arena", arena_metrics),
            ("rotas", rota_metrics),
            ("transport", transport_metrics),
            ("competitions", competition_metrics),
            ("notifications", notification_metrics),
            ("access", access_metrics),
            ("reports", report_metrics),
            ("portal", portal_metrics),
            ("portability", portability_metrics),
        )
    }
    billing = billing_health(store)["metrics"]
    assert isinstance(billing, dict)
    livery: dict[str, object] = (
        livery_metrics(store) if livery_tables_present(store) else {"error": "not migrated"}
    )
    return {
        "ok": all(check.status == "ok" for check in checks),
        "version": __version__,
        "database": str(store.path),
        "checks": [check.to_dict() for check in checks],
        "yard": yard,
        "livery": livery_health(store),
        "metrics": {
            "counters": counters,
            "durations": horse["durations"],
            "livery": livery,
            "billing": billing,
            **safe,
        },
    }


def metric_counters(store: Store) -> dict[str, int]:
    """Health counters flattened for ``hoofline metrics`` export.

    Horse/yard counters as-is; stock, lesson, arena, rota,
    transport, competition, notification, access, report, portal, and
    portability counters
    group-prefixed. Non-numeric leaves are skipped.
    """
    metrics = health_report(store)["metrics"]
    out: dict[str, int] = {}
    if isinstance(metrics, dict):
        counters = metrics.get("counters")
        if isinstance(counters, dict):
            for name in sorted(counters):
                flatten_counters(str(name), counters[name], out)
        excluded = {"counters", "durations", "livery", "billing", "health_records"}
        groups = tuple(name for name in metrics if name not in excluded)
        for group in groups:
            flatten_counters(group, metrics.get(group), out)
    return out
