"""Report CLI: definitions, analytics, runs, KPIs, metrics, text mirror."""

from pathlib import Path

import pytest

from conftest import run_cli


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> str:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    return db


def test_definition_run_and_kpi_flow(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    created = run_cli(
        capsys,
        db,
        "report",
        "definition",
        "set",
        "--actor",
        "jo",
        "--code",
        "OCC",
        "--name",
        "Occupancy",
        "--kind",
        "occupancy",
        "--group-by",
        "barn",
    )
    assert created["code"] == "OCC" and created["params"] == {"group_by": "barn"}
    run = run_cli(
        capsys,
        db,
        "report",
        "run",
        "OCC",
        "--actor",
        "jo",
        "--from",
        "2027-01-01",
        "--to",
        "2027-02-01",
    )
    assert run["status"] == "completed" and run["as_of"] == "2027-01-31"
    runs = run_cli(capsys, db, "report", "runs", "list", "--definition", "OCC")
    assert runs["total"] == 1
    shown = run_cli(capsys, db, "report", "runs", "show", run["ref"])
    assert shown["ref"] == run["ref"]
    kpis = run_cli(capsys, db, "report", "kpi", "list", "--run", run["ref"])
    assert kpis["total"] == 1 and kpis["items"][0]["metric"] == "occupancy_bp"
    snapshot = run_cli(
        capsys,
        db,
        "report",
        "kpi",
        "snapshot",
        "--actor",
        "jo",
        "--from",
        "2027-01-01",
        "--to",
        "2027-02-01",
    )
    assert len(snapshot["kpi_refs"]) >= 7
    metrics = run_cli(capsys, db, "report", "metrics")
    assert metrics["definitions_total"] == 1 and metrics["runs_total"] == 1


def test_analytics_commands_and_text_output(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db = _seeded(capsys, tmp_path)
    for command in (
        "occupancy",
        "revenue",
        "ageing",
        "lessons",
        "feed-cost",
        "health",
        "staff",
        "summary",
    ):
        payload = run_cli(
            capsys, db, "report", command, "--from", "2027-01-01", "--to", "2027-02-01"
        )
        assert payload["kind"] == command.replace("-", "_")
        assert payload["kpis"]
    from hoofline.cli import main

    assert (
        main(["--db", db, "report", "occupancy", "--from", "2027-01-01", "--to", "2027-02-01"]) == 0
    )
    text = capsys.readouterr().out
    assert "kind: occupancy" in text and "occupancy_bp" in text
    health = run_cli(capsys, db, "health")
    names = [check["name"] for check in health["checks"]]
    assert "reports" in names
    assert health["metrics"]["reports"]["definitions_total"] == 0
