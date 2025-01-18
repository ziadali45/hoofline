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
