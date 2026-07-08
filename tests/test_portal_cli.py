"""Portal CLI end to end: issue, view, request, decide, metrics."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.conftest import cli_owner, run_cli

from hoofline.cli import main


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    owner = cli_owner(capsys, db, "Sam Reed")
    issued = run_cli(
        capsys,
        db,
        "portal",
        "token",
        "issue",
        "--actor",
        "jo",
        "--owner",
        owner["ref"],
        "--label",
        "phone",
        "--scope",
        "profile",
        "--scope",
        "horses",
        "--scope",
        "requests",
        "--ttl-days",
        "30",
        "--at",
        "2027-01-01T09:00:00Z",
    )
    return db, {"owner": owner, "issued": issued}


def test_cli_token_issue_view_and_list(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = _seeded(capsys, tmp_path)
    issued = refs["issued"]
    assert issued["token"].startswith("hpt_")
    assert issued["scopes"] == ["profile", "horses", "requests"]
    listed = run_cli(capsys, db, "portal", "token", "list", "--owner", refs["owner"]["ref"])
    assert listed["total"] == 1
    assert "token" not in listed["items"][0]
    view = run_cli(
        capsys,
        db,
        "portal",
        "view",
        "--token",
        issued["token"],
        "--scope",
        "profile",
        "--at",
        "2027-01-02T09:00:00Z",
    )
    assert view["owner"]["display_name"] == "Sam Reed"
    auth = run_cli(
        capsys,
        db,
        "portal",
        "token",
        "auth",
        "--token",
        issued["token"],
        "--scope",
        "horses",
        "--at",
        "2027-01-02T09:00:00Z",
    )
    assert auth["owner_ref"] == refs["owner"]["ref"]
    metrics = run_cli(capsys, db, "portal", "metrics", "--at", "2027-01-02T09:00:00Z")
    assert metrics["tokens_total"] == 1
    assert metrics["access_by_result"] == {"allowed": 2}


def test_cli_denied_token_exit_code_5(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = _seeded(capsys, tmp_path)
    code = main(
        [
            "--db",
            db,
            "--json",
            "portal",
            "view",
            "--token",
            refs["issued"]["token"],
            "--scope",
            "invoices",
            "--at",
            "2027-01-02T09:00:00Z",
        ]
    )
    assert code == 5
    err = json.loads(capsys.readouterr().err)
    assert err["error"] == "permission_denied"
    assert err["detail"] == "missing_scope"
    access = run_cli(capsys, db, "portal", "access", "list", "--result", "denied")
    assert access["total"] == 1
    assert access["items"][0]["reason"] == "missing_scope"


def test_cli_request_flow_and_revoke(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = _seeded(capsys, tmp_path)
    raw = refs["issued"]["token"]
    created = run_cli(
        capsys,
        db,
        "portal",
        "request",
        "create",
        "--token",
        raw,
        "--kind",
        "lesson",
        "--subject",
        "Swap lesson",
        "--body",
        "Friday instead",
        "--amount-cents",
        "6000",
        "--at",
        "2027-01-02T09:00:00Z",
    )
    assert created["status"] == "pending" and created["amount_cents"] == 6000
    mine = run_cli(
        capsys, db, "portal", "request", "mine", "--token", raw, "--at", "2027-01-02T10:00:00Z"
    )
    assert mine["total"] == 1
    decided = run_cli(
        capsys,
        db,
        "portal",
        "request",
        "decide",
        "--actor",
        "jo",
        created["ref"],
        "--decision",
        "approved",
        "--note",
        "Booked",
        "--at",
        "2027-01-03T09:00:00Z",
    )
    assert decided["status"] == "approved"
    events = run_cli(capsys, db, "portal", "request", "events", created["ref"])
    assert [item["event"] for item in events["items"]] == ["submitted", "approved"]
    revoked = run_cli(
        capsys,
        db,
        "portal",
        "token",
        "revoke",
        "--actor",
        "jo",
        refs["issued"]["ref"],
        "--reason",
        "lost",
        "--at",
        "2027-01-04T09:00:00Z",
    )
    assert revoked["status"] == "revoked"
    code = main(
        [
            "--db",
            db,
            "--json",
            "portal",
            "token",
            "auth",
            "--token",
            raw,
            "--at",
            "2027-01-04T10:00:00Z",
        ]
    )
    assert code == 5
    capsys.readouterr()
