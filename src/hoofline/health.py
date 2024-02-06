"""Health checks for the yard database and its environment.

Each check returns a named status instead of raising, so the CLI can
report every problem at once. ``ok`` is true only when all checks
pass; a check that cannot run reports ``error`` with the reason.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass

from hoofline import __version__
from hoofline.schema import MIGRATIONS, current_version
from hoofline.store import Store

MIN_FREE_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class Check:
    """One health check outcome."""

    name: str
    status: str  # "ok" | "warn" | "error"
    detail: str

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "status": self.status, "detail": self.detail}


def _run(name: str, check: Callable[[], Check]) -> Check:
    """Health checks report failures; they never raise to the CLI."""
    try:
        return check()
    except Exception as exc:
        return Check(name, "error", str(exc))


def check_database(store: Store) -> Check:
    """SQLite integrity and foreign-key consistency."""
    row = store.query_one("PRAGMA integrity_check")
    fk = store.query("PRAGMA foreign_key_check")
    result = str(row["integrity_check"]) if row else "no result"
    if result != "ok":
        return Check("database", "error", f"integrity_check: {result}")
    if fk:
        return Check("database", "error", f"{len(fk)} foreign key violations")
    return Check("database", "ok", "integrity ok, foreign keys consistent")


def check_schema(store: Store) -> Check:
    """Applied schema version matches the newest known migration."""
    applied = current_version(store)
    latest = MIGRATIONS[-1].version
    if applied == 0:
        return Check("schema", "error", "database not initialized; run init")
    if applied < latest:
        return Check("schema", "warn", f"schema at {applied}, latest is {latest}; run init")
    return Check("schema", "ok", f"schema version {applied}")


def check_disk(store: Store) -> Check:
    """Free space beside the database file."""
    free = shutil.disk_usage(store.path.parent).free
    if free < MIN_FREE_BYTES:
        return Check("disk", "warn", f"only {free} bytes free")
    return Check("disk", "ok", f"{free} bytes free")


def health_report(store: Store) -> dict[str, object]:
    """Aggregate all checks; ``ok`` only when every check passes."""
    checks = [
        _run("database", lambda: check_database(store)),
        _run("schema", lambda: check_schema(store)),
        _run("disk", lambda: check_disk(store)),
    ]
    return {
        "ok": all(check.status == "ok" for check in checks),
        "version": __version__,
        "database": str(store.path),
        "checks": [check.to_dict() for check in checks],
    }
