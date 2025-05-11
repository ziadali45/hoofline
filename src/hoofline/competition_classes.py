"""Competition classes (migration 66): fee, capacity, listing.

Classes may be added, repriced, or resized only while their
competition is draft or open. Repricing never rewrites entered
fees, which are snapshots taken at entry time; resizing may not
drop capacity below the live entry count.
"""

from __future__ import annotations

import sqlite3

from hoofline.competition_common import class_code
from hoofline.errors import ConflictError, NotFoundError


def fetch_class(
    conn: sqlite3.Connection, competition: dict[str, object], code: str
) -> dict[str, object]:
    """The one class lookup (by competition + normalized code)."""
    cleaned = class_code(code)
    row = conn.execute(
        "SELECT * FROM competition_classes WHERE competition_id = ? AND code = ?",
        (competition["id"], cleaned),
    ).fetchone()
    if row is None:
        raise NotFoundError("competition class not found", detail=cleaned)
    return dict(row)


def require_classes_editable(competition: dict[str, object]) -> None:
    if competition["status"] not in ("draft", "open"):
        raise ConflictError(
            "classes are frozen once entries close", detail=str(competition["status"])
        )
