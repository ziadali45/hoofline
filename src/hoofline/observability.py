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
from typing import Any, TextIO, cast

import structlog

from hoofline import __version__
from hoofline.error_tracking import init_error_tracking
from hoofline.feed import stock_metrics
from hoofline.horse_queries import horse_stats
from hoofline.lesson_report import lesson_health, lesson_metrics
from hoofline.metrics import Metrics
from hoofline.schema import SCHEMA_VERSION, current_version
from hoofline.store import Store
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
    rows = store.query("SELECT status, count(*) AS n FROM owners GROUP BY status")
    counts = {str(row["status"]): int(str(row["n"])) for row in rows}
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


def _horses_table_exists(store: Store) -> bool:
    table = store.query_one(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'horses'"
    )
    return table is not None


def check_horses(store: Store) -> Check:
    """Passport risk among expected/resident/away horses is a warning."""
    if not _horses_table_exists(store):
        return Check("horses", "warn", "horses table missing; run init")
    stats = horse_stats(store)
    risk = (
        int(str(stats["passport_missing"]))
        + int(str(stats["passport_expired"]))
        + int(str(stats["passport_expires_soon"]))
    )
    detail = (
        f"{stats['total']} horses, {stats['active_flags']} active flags, {risk} passport warnings"
    )
    return Check("horses", "warn" if risk else "ok", detail)


def horse_metrics(store: Store) -> dict[str, object]:
    """Horse counters as a Metrics snapshot; empty before migration 15."""
    if not _horses_table_exists(store):
        return Metrics().snapshot()
    stats = horse_stats(store)
    metrics = Metrics()
    by_status = stats["by_status"]
    if isinstance(by_status, dict):
        for status, count in by_status.items():
            if int(str(count)):
                metrics.increment(f"horses_{status}", int(str(count)))
    for key in ("passport_missing", "passport_expired", "passport_expires_soon", "active_flags"):
        if int(str(stats[key])):
            metrics.increment(key, int(str(stats[key])))
    return metrics.snapshot()


def check_yard(store: Store) -> Check:
    """Yard invariants (boxes/paddocks/turnout) as a health check."""
    result = yard_health(store)
    return Check("yard", str(result["status"]), str(result["detail"]))


def check_stock(store: Store) -> Check:
    """Feed stock: negative on-hand is an error, reorder is detail."""
    metrics = stock_metrics(store)
    negative = int(str(metrics["negative_on_hand_items"]))
    if negative:
        return Check("stock", "error", f"{negative} items with negative on-hand")
    return Check(
        "stock",
        "ok",
        f"{metrics['items_active']} active items, "
        f"{metrics['reorder_count']} at/below reorder level, "
        f"value {metrics['on_hand_value_cents']} USD cents",
    )


def check_lessons(store: Store) -> Check:
    """Lessons: overlapping live lessons or over-capacity is an error."""
    result = lesson_health(store)
    return Check("lessons", str(result["status"]), str(result["detail"]))


def _safe_metrics(fn: Callable[[Store], dict[str, object]], store: Store) -> dict[str, object]:
    try:
        return fn(store)
    except Exception as exc:  # uninitialized database: schema check says so
        return {"error": str(exc)}


def health_report(store: Store) -> dict[str, object]:
    """Aggregate all checks; ``ok`` only when every check passes."""
    checks = [
        _run_check("database", lambda: check_database(store)),
        _run_check("schema", lambda: check_schema(store)),
        _run_check("owners", lambda: check_owners(store)),
        _run_check("horses", lambda: check_horses(store)),
        _run_check("disk", lambda: check_disk(store)),
        _run_check("yard", lambda: check_yard(store)),
        _run_check("stock", lambda: check_stock(store)),
        _run_check("lessons", lambda: check_lessons(store)),
    ]
    yard = yard_health(store)
    yard_counters = yard_metrics(store)["counters"] if yard_tables_present(store) else {}
    horse = horse_metrics(store)
    horse_counters = horse["counters"] if isinstance(horse["counters"], dict) else {}
    counters = {**horse_counters, **(yard_counters if isinstance(yard_counters, dict) else {})}
    stock = _safe_metrics(stock_metrics, store)
    lessons = _safe_metrics(lesson_metrics, store)
    return {
        "ok": all(check.status == "ok" for check in checks),
        "version": __version__,
        "database": str(store.path),
        "checks": [check.to_dict() for check in checks],
        "yard": yard,
        "metrics": {
            "counters": counters,
            "durations": horse["durations"],
            "stock": stock,
            "lessons": lessons,
        },
    }


def _flatten(prefix: str, value: object, out: dict[str, int]) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, int):
        out[prefix] = value
    elif isinstance(value, dict):
        for key in sorted(value):
            _flatten(f"{prefix}_{key}", value[key], out)


def metric_counters(store: Store) -> dict[str, int]:
    """All health counters flattened to one name -> value mapping.

    This is the export surface behind ``hoofline metrics``: horse
    and yard counters as-is, stock and lesson counters prefixed by
    their group (``stock_items_active``, ``lessons_lessons_total``).
    Non-numeric leaves (an uninitialized database's error string)
    are skipped; the schema health check reports that state.
    """
    metrics = health_report(store)["metrics"]
    out: dict[str, int] = {}
    if isinstance(metrics, dict):
        counters = metrics.get("counters")
        if isinstance(counters, dict):
            for name in sorted(counters):
                _flatten(str(name), counters[name], out)
        for group in ("stock", "lessons"):
            _flatten(group, metrics.get(group), out)
    return out
