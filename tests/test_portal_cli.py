"""Portal CLI end to end: issue, view, request, decide, metrics."""
from __future__ import annotations

from pathlib import Path

import pytest
from tests.conftest import cli_owner, run_cli


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    owner = cli_owner(capsys, db, "Sam Reed")
    issued = run_cli(
        capsys, db, "portal", "token", "issue", "--actor", "jo",
        "--owner", owner["ref"], "--label", "phone",
        "--scope", "profile", "--scope", "horses", "--scope", "requests",
        "--ttl-days", "30", "--at", "2027-01-01T09:00:00Z")
    return db, {"owner": owner, "issued": issued}


def test_cli_token_issue_view_and_list(capsys: pytest.CaptureFixture[str],
                                       tmp_path: Path) -> None:
    db, refs = _seeded(capsys, tmp_path)
    issued = refs["issued"]
    assert issued["token"].startswith("hpt_")
    assert issued["scopes"] == ["profile", "horses", "requests"]
    listed = run_cli(capsys, db, "portal", "token", "list", "--owner",
                     refs["owner"]["ref"])
    assert listed["total"] == 1
    assert "token" not in listed["items"][0]
    view = run_cli(capsys, db, "portal", "view", "--token", issued["token"],
                   "--scope", "profile", "--at", "2027-01-02T09:00:00Z")
    assert view["owner"]["display_name"] == "Sam Reed"
    auth = run_cli(capsys, db, "portal", "token", "auth", "--token",
                   issued["token"], "--scope", "horses",
                   "--at", "2027-01-02T09:00:00Z")
    assert auth["owner_ref"] == refs["owner"]["ref"]
    metrics = run_cli(capsys, db, "portal", "metrics",
                      "--at", "2027-01-02T09:00:00Z")
    assert metrics["tokens_total"] == 1
    assert metrics["access_by_result"] == {"allowed": 2}
