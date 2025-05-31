"""Transport CLI: vehicle/hire-box/transport end to end, JSON mirror."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.conftest import run_cli

from hoofline.cli import main


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    owner = run_cli(
        capsys,
        db,
        "owner",
        "add",
        "--actor",
        "jo",
        "--kind",
        "person",
        "--display-name",
        "Ana Ruiz",
        "--status",
        "active",
    )
    horse = run_cli(
        capsys,
        db,
        "horse",
        "add",
        "--actor",
        "jo",
        "--name",
        "Amber",
        "--breed",
        "Arabian",
        "--sex",
        "mare",
        "--birth-date",
        "2020-05-01",
        "--colour",
        "bay",
        "--height-cm",
        "152",
        "--status",
        "resident",
    )
    vehicle = run_cli(
        capsys,
        db,
        "vehicle",
        "add",
        "--actor",
        "jo",
        "--name",
        "Big Lorry",
        "--kind",
        "lorry",
        "--capacity-horses",
        "4",
        "--plate",
        "AB123",
        "--base-cents",
        "5000",
        "--per-km-cents",
        "80",
    )
    box = run_cli(
        capsys,
        db,
        "hire-box",
        "add",
        "--actor",
        "jo",
        "--name",
        "Travelling Box 1",
        "--capacity-horses",
        "2",
        "--daily-cents",
        "1500",
    )
    refs = {
        "owner": owner["ref"],
        "horse": horse["ref"],
        "vehicle": vehicle["ref"],
        "box": box["ref"],
    }
    return db, refs


def _book(capsys: pytest.CaptureFixture[str], db: str, refs: dict) -> dict:
    return run_cli(
        capsys,
        db,
        "transport",
        "book",
        "--actor",
        "jo",
        "--vehicle",
        refs["vehicle"],
        "--owner",
        refs["owner"],
        "--starts-at",
        "2027-02-01T08:00:00Z",
        "--ends-at",
        "2027-02-01T18:00:00Z",
        "--purpose",
        "show",
        "--horse",
        refs["horse"],
        "--external-driver",
        "Rita Fox",
        "--hire-box",
        refs["box"],
    )


def test_cli_vehicle_and_box(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = _seeded(capsys, tmp_path)
    shown = run_cli(capsys, db, "vehicle", "show", refs["vehicle"])
    assert shown["plate"] == "AB123"
    listing = run_cli(capsys, db, "vehicle", "list", "--kind", "lorry")
    assert listing["total"] == 1
    boxes = run_cli(capsys, db, "hire-box", "list", "--status", "available")
    assert boxes["total"] == 1
    rated = run_cli(
        capsys, db, "hire-box", "rate", refs["box"], "--actor", "jo", "--daily-cents", "2000"
    )
    assert rated["daily_cents"] == 2000


def test_cli_booking_flow(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = _seeded(capsys, tmp_path)
    booking = _book(capsys, db, refs)
    ref = booking["ref"]
    assert booking["status"] == "requested"
    leg = run_cli(
        capsys,
        db,
        "transport",
        "add-leg",
        ref,
        "--actor",
        "jo",
        "--from",
        "Yard",
        "--to",
        "Showground",
        "--distance-km-x10",
        "125",
        "--depart-at",
        "2027-02-01T08:30:00Z",
        "--arrive-at",
        "2027-02-01T10:00:00Z",
    )
    assert leg["total_km_x10"] == 125
    charge = run_cli(capsys, db, "transport", "charge", "show", ref)
    assert charge["total_cents"] == 5000 + 1000 + 1500
    assert charge["finalized"] is False
    sheet = run_cli(capsys, db, "transport", "manifest", ref)
    assert sheet["vehicle_plate"] == "AB123"
    assert sheet["horses"][0]["name"] == "Amber"
    run_cli(capsys, db, "transport", "confirm", ref, "--actor", "jo")
    run_cli(capsys, db, "transport", "start", ref, "--actor", "jo")
    done = run_cli(capsys, db, "transport", "complete", ref, "--actor", "jo")
    assert done["status"] == "completed"
    assert done["amount_cents"] == 7500
    metrics = run_cli(capsys, db, "transport", "metrics")
    assert metrics["bookings_total"] == 1
    assert metrics["charges_finalized_cents"] == 7500


def test_cli_cancel_fee_and_text_mirror(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = _seeded(capsys, tmp_path)
    booking = _book(capsys, db, refs)
    ref = booking["ref"]
    cancelled = run_cli(
        capsys,
        db,
        "transport",
        "cancel",
        ref,
        "--actor",
        "jo",
        "--at",
        "2027-01-31T08:00:00Z",
        "--reason",
        "rain",
    )
    assert cancelled["fee_bp"] == 5000
    assert cancelled["fee_cents"] == 3250  # half of 6500
    # Text output mirrors the JSON fields.
    assert main(["--db", db, "transport", "charge", "show", ref]) == 0
    text = capsys.readouterr().out
    assert "code: cancellation_fee" in text
    assert "amount_cents: 3250" in text
    assert main(["--db", db, "--json", "transport", "list", "--status", "cancelled"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 1


def test_cli_errors_exit_codes(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = _seeded(capsys, tmp_path)
    # Conflict: double-book the vehicle.
    _book(capsys, db, refs)
    code = main(
        [
            "--db",
            db,
            "--json",
            "transport",
            "book",
            "--actor",
            "jo",
            "--vehicle",
            refs["vehicle"],
            "--owner",
            refs["owner"],
            "--starts-at",
            "2027-02-01T09:00:00Z",
            "--ends-at",
            "2027-02-01T12:00:00Z",
            "--purpose",
            "vet",
            "--horse",
            refs["horse"],
            "--external-driver",
            "Rita Fox",
        ]
    )
    assert code == 4
    err = json.loads(capsys.readouterr().err)
    assert err["error"] == "conflict"
    # Not found and validation exit codes.
    assert main(["--db", db, "vehicle", "show", "VEH-NOPE00"]) == 3
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                db,
                "transport",
                "book",
                "--actor",
                "jo",
                "--vehicle",
                refs["vehicle"],
                "--owner",
                refs["owner"],
                "--starts-at",
                "2027-03-01T08:00:00Z",
                "--ends-at",
                "2027-03-01T18:00:00Z",
                "--purpose",
                "show",
                "--horse",
                refs["horse"],
            ]
        )
        == 2
    )  # no driver
    capsys.readouterr()
