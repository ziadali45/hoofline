"""Competition CLI: full show flow, text/JSON parity, error codes."""

from pathlib import Path

import pytest

from competition_fixtures import eligible_horse
from conftest import make_owner, run_cli
from hoofline.schema import apply_migrations
from hoofline.store import Store


def seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    """Owner/horse seeded via services; competition via the CLI."""
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    with Store(Path(db)) as store:
        apply_migrations(store)
        owner, horse = make_owner(store), eligible_horse(store)
    argv = ["competition", "create", "--actor", "jo", "--name", "Spring Show"]
    argv += ["--venue", "Main Arena", "--starts-on", "2027-05-10"]
    argv += ["--ends-on", "2027-05-11", "--entries-close-on", "2027-05-01"]
    comp = run_cli(capsys, db, *argv)
    argv = ["class", "add", comp["ref"], "--actor", "jo", "--code", "DRESSAGE"]
    argv += ["--name", "Novice", "--entry-fee-cents", "2500", "--max-entries", "2"]
    run_cli(capsys, db, *argv)
    run_cli(capsys, db, "competition", "open", comp["ref"], "--actor", "jo")
    refs = {"owner": owner["ref"], "horse": horse["ref"], "competition": comp["ref"]}
    return db, refs
