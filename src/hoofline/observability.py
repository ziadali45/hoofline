"""Observability: structured logging, metrics, and health checks.

Logs are JSON lines to stderr (stdout belongs to command output),
metrics summarize one short-lived CLI invocation, and health checks
report named statuses instead of raising so every problem shows.
"""

from __future__ import annotations

import logging
import shutil
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, TextIO, cast

import structlog

from hoofline import __version__
from hoofline.billing_report import billing_metrics
from hoofline.errors import ValidationError
from hoofline.feed import stock_metrics
from hoofline.horse_queries import horse_stats
from hoofline.schema import SCHEMA_VERSION, current_version
from hoofline.store import Store
from hoofline.validation import require_text
from hoofline.yard_report import yard_health, yard_metrics, yard_tables_present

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


def log_event(event: str, *, level: str = "info", **fields: object) -> None:
    """Emit one structured event at ``level`` with extra fields."""
    logger = get_logger()
    method = getattr(logger, level.lower(), None)
    if method is None:
        raise ValueError(f"unknown log level: {level}")
    method(event, **fields)


class Metrics:
    """Thread-safe counters plus named duration samples."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, int] = {}
        self._durations: dict[str, list[float]] = {}

    def increment(self, name: str, amount: int = 1) -> int:
        key = require_text(name, "metric name", max_length=80)
        if isinstance(amount, bool) or not isinstance(amount, int) or amount == 0:
            raise ValidationError("metric amount must be a nonzero integer")
        with self._lock:
            self._counters[key] = self._counters.get(key, 0) + amount
            return self._counters[key]

    def observe_ms(self, name: str, milliseconds: float) -> None:
        key = require_text(name, "metric name", max_length=80)
        if milliseconds < 0:
            raise ValidationError("duration must not be negative")
        with self._lock:
            self._durations.setdefault(key, []).append(float(milliseconds))

    @contextmanager
    def timed(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.observe_ms(name, (time.perf_counter() - start) * 1000.0)

    def _aggregates(self) -> tuple[dict[str, int], dict[str, dict[str, object]]]:
        with self._lock:
            counters = dict(sorted(self._counters.items()))
            durations: dict[str, dict[str, object]] = {
                name: {
                    "count": len(samples),
                    "total_ms": round(sum(samples), 3),
                    "max_ms": round(max(samples), 3),
                }
                for name, samples in sorted(self._durations.items())
            }
        return counters, durations

    def snapshot(self) -> dict[str, object]:
        counters, durations = self._aggregates()
        return {"counters": counters, "durations": durations}

    def render_text(self) -> str:
        counters, durations = self._aggregates()
        lines = [f"{name} {value}" for name, value in counters.items()]
        lines += [f"{name}_ms_total {stats['total_ms']}" for name, stats in durations.items()]
        return "\n".join(lines)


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


def _billing_tables_present(store: Store) -> bool:
    table = store.query_one(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'invoices'"
    )
    return table is not None


def check_billing(store: Store) -> Check:
    """Billing: overdue money is a warning, outstanding is detail."""
    if not _billing_tables_present(store):
        return Check("billing", "warn", "invoices table missing; run init")
    metrics = billing_metrics(store)
    overdue = int(str(metrics["overdue_cents"]))
    detail = (
        f"outstanding {metrics['outstanding_cents']} USD cents, "
        f"overdue {overdue} USD cents, "
        f"credit remaining {metrics['credit_remaining_cents']} USD cents"
    )
    return Check("billing", "warn" if overdue else "ok", detail)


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
        _run_check("billing", lambda: check_billing(store)),
    ]
    yard = yard_health(store)
    yard_counters = yard_metrics(store)["counters"] if yard_tables_present(store) else {}
    horse = horse_metrics(store)
    horse_counters = horse["counters"] if isinstance(horse["counters"], dict) else {}
    counters = {**horse_counters, **(yard_counters if isinstance(yard_counters, dict) else {})}
    try:
        stock: dict[str, object] = stock_metrics(store)
    except Exception as exc:  # uninitialized database: schema check says so
        stock = {"error": str(exc)}
    billing: dict[str, object] = (
        billing_metrics(store) if _billing_tables_present(store) else {"error": "not migrated"}
    )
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
            "billing": billing,
        },
    }
