"""Shared test fixtures: tools on path, initialized yard database."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from hoofline.owners import add_owner
from hoofline.schema import apply_migrations
from hoofline.store import Store


def make_owner(store: Store, name: str = "Sam Reed", **over: object) -> dict[str, object]:
    """Create an active person owner, overriding fields as needed."""
    args: dict[str, object] = {
        "actor": "jo",
        "kind": "person",
        "display_name": name,
        "legal_name": None,
        "email": None,
        "phone": None,
        "status": "active",
    }
    args.update(over)
    return add_owner(store, **args)  # type: ignore[arg-type]


@pytest.fixture()
def yard_store(tmp_path: Path) -> Store:
    """An open store with foundation migrations applied."""
    store = Store(tmp_path / "yard.db").open()
    apply_migrations(store)
    yield store
    store.close()
