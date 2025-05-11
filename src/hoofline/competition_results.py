"""Competition results (migration 68).

A result is recorded once, for a ``started`` entry while its
competition is ``running``, and moves the entry to ``placed``,
``eliminated``, or ``retired`` in the same transaction. Placings
1-6 are unique per class unless every entry sharing the placing
is marked ``tied``; placings below 6 may repeat freely. Scores
are integer hundredths and prizes integer USD cents.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.validation import require_int, require_money_cents


def validate_result(
    outcome: str, placing: int | None, score_x100: int | None, prize_cents: int, tied: bool
) -> tuple[int | None, int | None, int]:
    """Outcome/placing/score/prize consistency, loudly validated."""
    if outcome == "placed":
        if placing is None:
            raise ValidationError("placed outcome requires a placing")
        clean_placing: int | None = require_int(placing, "placing", minimum=1, maximum=1000)
    else:
        if placing is not None:
            raise ValidationError(f"{outcome} outcome must not carry a placing")
        if tied:
            raise ValidationError("only a placed outcome can be tied")
        clean_placing = None
    clean_score = (
        None if score_x100 is None else require_int(score_x100, "score_x100", minimum=0)
    )
    return clean_placing, clean_score, require_money_cents(prize_cents, "prize_cents")


def check_placing_free(
    conn: sqlite3.Connection, class_id: object, placing: int | None, tied: bool
) -> None:
    """Placings 1-6 unique per class unless all sharers are tied."""
    if placing is None or placing > 6:
        return
    rows = conn.execute(
        "SELECT tied FROM competition_results WHERE class_id = ? AND placing = ?",
        (class_id, placing),
    ).fetchall()
    if rows and not (tied and all(int(row[0]) == 1 for row in rows)):
        raise ConflictError(
            "placing already taken in this class",
            detail=f"placing {placing}; ties need tied=1 on both entries",
        )
