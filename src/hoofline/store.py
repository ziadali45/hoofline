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

from hoofline.config import DEFAULT_BUSY_TIMEOUT_MS, MAX_BUSY_TIMEOUT_MS, MIN_BUSY_TIMEOUT_MS
from hoofline.errors import StorageError, ValidationError
from hoofline.validation import require_int


class Store:
    """Owns one SQLite connection and its pragmas."""

    def __init__(self, path: Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS) -> None:
        self.path = path
        try:
            self.busy_timeout_ms = require_int(
                busy_timeout_ms,
                "busy timeout",
                minimum=MIN_BUSY_TIMEOUT_MS,
                maximum=MAX_BUSY_TIMEOUT_MS,
            )
        except ValidationError as exc:
            raise StorageError(exc.message, detail=exc.detail) from None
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

    def _apply_pragmas(self) -> None:
        conn = self.conn
        try:
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute(f"PRAGMA busy_timeout={int(self.busy_timeout_ms)}")
            conn.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.Error as exc:
            raise StorageError("cannot configure database", detail=str(exc)) from None
        if mode is None or str(mode[0]).lower() != "wal":
            raise StorageError("database did not enter WAL mode", detail=str(self.path))
        if self.path.exists():
            os.chmod(self.path, 0o600)

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> Store:
        return self.open()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def query(
        self, sql: str, params: tuple[object, ...] = ()
    ) -> list[dict[str, object]]:
        """Run a read with bound parameters; returns row dicts."""
        try:
            rows = self.conn.execute(sql, params).fetchall()
        except sqlite3.Error as exc:
            raise StorageError("query failed", detail=str(exc)) from None
        return [dict(row) for row in rows]

    def query_one(
        self, sql: str, params: tuple[object, ...] = ()
    ) -> dict[str, object] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def transaction(self) -> _Transaction:
        """One atomic ``BEGIN IMMEDIATE`` write unit; see module docs."""
        return _Transaction(self)


class _Transaction:
    """``BEGIN IMMEDIATE`` unit of work: commit or roll back whole."""

    def __init__(self, store: Store) -> None:
        self._store = store

    def __enter__(self) -> sqlite3.Connection:
        conn = self._store.conn
        if conn.in_transaction:
            raise StorageError("nested transactions are not supported")
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as exc:
            raise StorageError("cannot begin transaction", detail=str(exc)) from None
        return conn

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        conn = self._store.conn
        try:
            conn.execute("ROLLBACK" if exc_type is not None else "COMMIT")
        except sqlite3.Error as err:
            raise StorageError("cannot finish transaction", detail=str(err)) from None

