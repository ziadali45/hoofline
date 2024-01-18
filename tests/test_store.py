"""Store: pragmas, permissions, bound params, atomic transactions."""

import os
import stat
from pathlib import Path

import pytest

from hoofline.errors import StorageError
from hoofline.store import Store


def test_open_applies_pragmas_and_permissions(tmp_path: Path) -> None:
    path = tmp_path / "yard.db"
    with Store(path) as store:
        assert store.query_one("PRAGMA journal_mode") == {"journal_mode": "wal"}
        assert store.query_one("PRAGMA foreign_keys") == {"foreign_keys": 1}
        assert store.query_one("PRAGMA busy_timeout") == {"timeout": 5000}
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_query_uses_bound_parameters(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        rows = store.query("SELECT ? AS value", ("x'; DROP TABLE t; --",))
        assert rows == [{"value": "x'; DROP TABLE t; --"}]
        assert store.query_one("SELECT 1 AS one WHERE 0") is None


def test_transaction_commits_and_rolls_back(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        with store.transaction() as conn:
            conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
            conn.execute("INSERT INTO t (name) VALUES (?)", ("kept",))
        with pytest.raises(RuntimeError), store.transaction() as conn:
            conn.execute("INSERT INTO t (name) VALUES (?)", ("lost",))
            raise RuntimeError("boom")
        assert store.query("SELECT name FROM t") == [{"name": "kept"}]


def test_nested_transaction_and_unopened_store_rejected(tmp_path: Path) -> None:
    store = Store(tmp_path / "yard.db")
    with pytest.raises(StorageError):
        store.query("SELECT 1")
    with store.open(), store.transaction(), pytest.raises(StorageError), store.transaction():
        pass


def test_invalid_busy_timeout_rejected(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        Store(tmp_path / "yard.db", busy_timeout_ms=5)
