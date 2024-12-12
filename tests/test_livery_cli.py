"""Contract CLI end to end: JSON mirrors text, exit codes hold."""

import json
from pathlib import Path

import pytest

from hoofline.cli import main
from hoofline.schema import apply_migrations
from hoofline.store import Store
from tests.livery_fixtures import seed


def run(capsys: pytest.CaptureFixture[str], db: str, *argv: str) -> dict:
    assert main(["--db", db, "--json", *argv]) == 0
    return json.loads(capsys.readouterr().out)


def seeded(tmp_path: Path) -> tuple[str, str, str]:
    db = str(tmp_path / "yard.db")
    with Store(Path(db)) as store:
        apply_migrations(store)
        horse_ref, owner_ref, _ = seed(store)
    return db, horse_ref, owner_ref


def create(capsys: pytest.CaptureFixture[str], db: str, horse: str, owner: str) -> str:
    payload = run(
        capsys, db, "contract", "create", "--actor", "jo", "--horse", horse,
        "--owner", owner, "--package", "full", "--monthly-cents", "65000",
        "--starts-on", "2026-01-01", "--notice-days", "30",
    )
    return str(payload["ref"])
