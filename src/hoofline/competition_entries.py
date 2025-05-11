"""Competition entries (migration 67) and withdrawal refunds.

Entry is accepted only while the competition is ``open`` and
``today <= entries_close_on``. The horse needs a passport expiring
no earlier than ``ends_on`` and vaccination programmes current on
``starts_on`` (at least one active programme, none due before the
start). Class capacity is a hard cap on live (non-withdrawn)
entries, one live entry per horse per class, and the fee snapshot
plus its ``entry_fees`` row are written in the entry transaction.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError


def _check_passport(conn: sqlite3.Connection, horse: dict[str, object], ends_on: str) -> None:
    row = conn.execute(
        "SELECT expires_on FROM passports WHERE horse_id = ?", (horse["id"],)
    ).fetchone()
    if row is None:
        raise ConflictError("horse has no passport", detail=str(horse["ref"]))
    if str(row[0]) < ends_on:
        raise ConflictError(
            "passport expires before competition ends",
            detail=f"{row[0]} < {ends_on}",
        )


def _check_vaccination(conn: sqlite3.Connection, horse: dict[str, object], starts_on: str) -> None:
    row = conn.execute(
        "SELECT COUNT(*), MIN(next_due_on) FROM vaccination_programmes"
        " WHERE horse_id = ? AND status = 'active'",
        (horse["id"],),
    ).fetchone()
    if row is None or int(row[0]) == 0:
        raise ConflictError("horse has no active vaccination programme", detail=str(horse["ref"]))
    if str(row[1]) < starts_on:
        raise ConflictError(
            "vaccination not current on competition start",
            detail=f"next due {row[1]} < {starts_on}",
        )


def _check_window(competition: dict[str, object], today: str) -> None:
    if competition["status"] != "open":
        raise ConflictError("competition is not open for entries", detail=str(competition["status"]))
    if today > str(competition["entries_close_on"]):
        raise ConflictError(
            "entries have closed",
            detail=f"today {today} > close {competition['entries_close_on']}",
        )


def _check_capacity(conn: sqlite3.Connection, klass: dict[str, object]) -> None:
    row = conn.execute(
        "SELECT COUNT(*) FROM competition_entries WHERE class_id = ? AND status != 'withdrawn'",
        (klass["id"],),
    ).fetchone()
    live = int(row[0]) if row else 0
    if live >= int(str(klass["max_entries"])):
        raise ConflictError(
            "class is full", detail=f"{live} live entries, cap {klass['max_entries']}"
        )


def _check_not_entered(
    conn: sqlite3.Connection, klass: dict[str, object], horse: dict[str, object]
) -> None:
    row = conn.execute(
        "SELECT ref FROM competition_entries"
        " WHERE class_id = ? AND horse_id = ? AND status != 'withdrawn'",
        (klass["id"], horse["id"]),
    ).fetchone()
    if row is not None:
        raise ConflictError("horse already entered in this class", detail=str(row[0]))


def _check_eligible(
    conn: sqlite3.Connection,
    competition: dict[str, object],
    klass: dict[str, object],
    horse: dict[str, object],
    owner: dict[str, object],
    today: str,
) -> None:
    """Every entry gate in one place, in a stable order."""
    _check_window(competition, today)
    if horse["status"] in ("retired", "deceased"):
        raise ConflictError(f"{horse['status']} horse cannot compete", detail=str(horse["ref"]))
    if owner["status"] == "archived":
        raise ConflictError("archived owner cannot enter", detail=str(owner["ref"]))
    _check_passport(conn, horse, str(competition["ends_on"]))
    _check_vaccination(conn, horse, str(competition["starts_on"]))
    _check_not_entered(conn, klass, horse)
    _check_capacity(conn, klass)
