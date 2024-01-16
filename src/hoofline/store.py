"""SQLite store: one file, WAL, foreign keys, atomic writes.

Connections run with ``isolation_level=None`` so transaction control
is explicit: reads are plain selects, writes go through
:meth:`Store.transaction`, which issues ``BEGIN IMMEDIATE`` so a
writer holds the reserved lock for the whole unit of work. The
database file is created with ``0600`` permissions.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from types import TracebackType

from hoofline.config import DEFAULT_BUSY_TIMEOUT_MS
from hoofline.errors import StorageError


class Store:
    """Owns one SQLite connection and its pragmas."""

    def __init__(self, path: Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS) -> None:
        self.path = path
        self.busy_timeout_ms = busy_timeout_ms
        self._conn: sqlite3.Connection | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise StorageError("store is not open", detail=str(self.path))
        return self._conn

    def open(self) -> Store:
        if self._conn is not None:
            return self
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not self.path.exists():
                os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
            conn = sqlite3.connect(str(self.path), isolation_level=None)
        except OSError as exc:
            raise StorageError("cannot open database file", detail=str(exc)) from None
        conn.row_factory = sqlite3.Row
        self._conn = conn
        self._apply_pragmas()
        return self
