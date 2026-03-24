"""SQLite store and hash-chained audit log.

Connections run with ``isolation_level=None`` so transaction control
is explicit: writes go through :meth:`Store.transaction`
(``BEGIN IMMEDIATE``), the database file is ``0600``, and audit
entries hash-link to their predecessor inside the same transaction
as the mutation they describe, so edited history breaks the chain.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from hoofline.config import DEFAULT_BUSY_TIMEOUT_MS, MAX_BUSY_TIMEOUT_MS, MIN_BUSY_TIMEOUT_MS
from hoofline.errors import StorageError, ValidationError
from hoofline.records import utc_now_iso
from hoofline.validation import require_actor, require_int, require_text


@contextmanager
def _guard(message: str) -> Iterator[None]:
    """Translate OS/SQLite failures into one typed storage error."""
    try:
        yield
    except (OSError, sqlite3.Error) as exc:
        raise StorageError(message, detail=str(exc)) from None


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
        with _guard("cannot open database file"):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not self.path.exists():
                os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
            conn = sqlite3.connect(str(self.path), isolation_level=None)
        conn.row_factory = sqlite3.Row
        self._conn = conn
        self._apply_pragmas()
        return self

    def _apply_pragmas(self) -> None:
        conn = self.conn
        with _guard("cannot configure database"):
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute(f"PRAGMA busy_timeout={int(self.busy_timeout_ms)}")
            conn.execute("PRAGMA synchronous=NORMAL")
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

    def __exit__(self, *exc: object) -> None:
        self.close()

    def query(self, sql: str, params: tuple[object, ...] = ()) -> list[dict[str, object]]:
        """Run a read with bound parameters; returns row dicts."""
        with _guard("query failed"):
            rows = self.conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def query_one(self, sql: str, params: tuple[object, ...] = ()) -> dict[str, object] | None:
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
        with _guard("cannot begin transaction"):
            conn.execute("BEGIN IMMEDIATE")
        return conn

    def __exit__(self, *exc: object) -> None:
        conn = self._store.conn
        failed = bool(exc) and exc[0] is not None
        with _guard("cannot finish transaction"):
            conn.execute("ROLLBACK" if failed else "COMMIT")
        if failed and isinstance(exc[0], type) and issubclass(exc[0], sqlite3.IntegrityError):
            # Services that map integrity failures to conflicts catch
            # them inside the block; anything reaching here (for
            # example a foreign key added by the integrity block)
            # surfaces as one typed storage error, never a traceback.
            raise StorageError("integrity constraint failed", detail=str(exc[1])) from None


GENESIS_HASH = "0" * 64
_AUDIT_FIELDS = ("at", "actor", "action", "entity_type", "entity_id", "detail_json")


AUDIT_FIELDS = _AUDIT_FIELDS


def entry_hash_for(prev_hash: str, fields: tuple[str, ...]) -> str:
    """Hash one audit entry from its predecessor and field tuple."""
    material = "|".join((prev_hash, *fields))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def append_audit(
    conn: sqlite3.Connection,
    *,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    detail: dict[str, object] | None = None,
    at: str | None = None,
) -> str:
    """Append one audit entry inside ``conn``'s transaction."""
    fields = (
        at or utc_now_iso(),
        require_actor(actor),
        require_text(action, "action"),
        require_text(entity_type, "entity type"),
        str(entity_id),
        json.dumps(detail or {}, sort_keys=True),
    )
    row = conn.execute("SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    prev_hash = str(row[0]) if row else GENESIS_HASH
    entry_hash = entry_hash_for(prev_hash, fields)
    columns = ", ".join(_AUDIT_FIELDS)
    conn.execute(
        f"INSERT INTO audit_log ({columns}, prev_hash, entry_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (*fields, prev_hash, entry_hash),
    )
    return entry_hash


def first_broken_id(rows: list[dict[str, object]]) -> int | None:
    """Id of the first row that does not link/hash from its predecessor.

    Rows must be in chain order starting from the genesis entry;
    ``None`` means the whole chain verifies.
    """
    prev_hash = GENESIS_HASH
    for row in rows:
        expected = entry_hash_for(prev_hash, tuple(str(row[field]) for field in _AUDIT_FIELDS))
        if row["prev_hash"] != prev_hash or row["entry_hash"] != expected:
            return int(str(row["id"]))
        prev_hash = expected
    return None


def verify_chain(rows: list[dict[str, object]]) -> bool:
    """True when every row links to and hashes from its predecessor."""
    return first_broken_id(rows) is None


def domain_audit(entity_type: str) -> Callable[..., None]:
    """Audit callable pinned to one domain's ``entity_type``.

    Domain commons used to each wrap :func:`append_audit` with
    their entity type; ``audit = domain_audit("tack")`` replaces
    that wrapper with the same ``(conn, actor, action, entity_id,
    detail, at)`` call shape.
    """

    def audit(
        conn: sqlite3.Connection,
        actor: str,
        action: str,
        entity_id: str,
        detail: dict[str, object],
        at: str,
    ) -> None:
        append_audit(
            conn,
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=detail,
            at=at,
        )

    return audit


def audit_entry(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    detail: dict[str, object],
    stamp: str,
) -> None:
    """Positional shorthand for append_audit inside a transaction."""
    append_audit(
        conn,
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail,
        at=stamp,
    )
