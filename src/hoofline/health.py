"""Health checks for the yard database and its environment.

Each check returns a named status instead of raising, so the CLI can
report every problem at once. ``ok`` is true only when all checks
pass; a check that cannot run reports ``error`` with the reason.
"""

from __future__ import annotations

from dataclasses import dataclass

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


def check_database(store: Store) -> Check:
    """SQLite integrity and foreign-key consistency."""
    try:
        row = store.query_one("PRAGMA integrity_check")
        fk = store.query("PRAGMA foreign_key_check")
    except Exception as exc:  # health must report, not raise
        return Check("database", "error", str(exc))
    result = str(row["integrity_check"]) if row else "no result"
    if result != "ok":
        return Check("database", "error", f"integrity_check: {result}")
    if fk:
        return Check("database", "error", f"{len(fk)} foreign key violations")
    return Check("database", "ok", "integrity ok, foreign keys consistent")
