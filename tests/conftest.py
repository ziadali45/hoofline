"""Shared test fixtures: tools on path, initialized yard database."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from hoofline.schema import apply_migrations  # noqa: E402
from hoofline.store import Store  # noqa: E402


@pytest.fixture()
def yard_store(tmp_path: Path) -> Store:
    """An open store with foundation migrations applied."""
    store = Store(tmp_path / "yard.db").open()
    apply_migrations(store)
    yield store
    store.close()
