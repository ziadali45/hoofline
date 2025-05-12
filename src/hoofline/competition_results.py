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

from hoofline.competition_common import (
    ENTRY_TRANSITIONS,
    RESULT_OUTCOMES,
    audit,
    check_transition,
    fetch_ref,
    result_view,
)
from hoofline.competition_entries import entry_competition
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)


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
    clean_score = None if score_x100 is None else require_int(score_x100, "score_x100", minimum=0)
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


_RESULT_SELECT = (
    "SELECT r.*, e.ref AS entry_ref, e.rider_name, e.status AS entry_status,"
    " c.code AS class_code, h.ref AS horse_ref FROM competition_results r"
    " JOIN competition_entries e ON e.id = r.entry_id"
    " JOIN competition_classes c ON c.id = r.class_id"
    " JOIN competitions comp ON comp.id = c.competition_id"
    " JOIN horses h ON h.id = e.horse_id"
)
_RESULT_SORTS = {"placing": "r.placing", "score_x100": "r.score_x100", "id": "r.id"}


def _result_filters(
    competition_ref: str | None, class_code: str | None
) -> tuple[str, tuple[object, ...]]:
    clauses: list[str] = []
    params: tuple[object, ...] = ()
    if competition_ref is not None:
        clauses.append("comp.ref = ?")
        params += (require_text(competition_ref, "competition ref", max_length=20),)
    if class_code is not None:
        clauses.append("c.code = ?")
        params += (require_text(class_code, "class code", max_length=31).upper(),)
    return (f" WHERE {' AND '.join(clauses)}" if clauses else ""), params


def list_results(
    store: Store,
    *,
    page: Page,
    sort: str = "placing",
    competition_ref: str | None = None,
    class_code: str | None = None,
) -> dict[str, object]:
    """Paged results; competition/class filters, allow-list sort."""
    field, descending = require_sort(sort, tuple(_RESULT_SORTS))
    where, params = _result_filters(competition_ref, class_code)
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"{_RESULT_SELECT}{where} ORDER BY {_RESULT_SORTS[field]} {direction}, r.id"
        " LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    count = store.query_one(
        "SELECT COUNT(*) AS n FROM competition_results r"
        " JOIN competition_classes c ON c.id = r.class_id"
        f" JOIN competitions comp ON comp.id = c.competition_id{where}",
        params,
    )
    return page_of([result_view(r) for r in rows], int(str(count["n"])) if count else 0, page)


def record_result(
    store: Store,
    *,
    actor: str,
    entry_ref: str,
    outcome: str,
    placing: int | None = None,
    score_x100: int | None = None,
    prize_cents: int = 0,
    tied: bool = False,
    notes: str | None = None,
) -> dict[str, object]:
    """Record the single result for a started entry, atomically."""
    who = require_actor(actor)
    goal = require_choice(outcome, "outcome", RESULT_OUTCOMES)
    clean_placing, clean_score, prize = validate_result(
        goal, placing, score_x100, prize_cents, tied
    )
    stamp = utc_now_iso()
    with store.transaction() as conn:
        entry = fetch_ref(conn, "entry", entry_ref)
        check_transition(ENTRY_TRANSITIONS, "entry", str(entry["status"]), goal)
        competition = entry_competition(conn, entry)
        if competition["status"] != "running":
            raise ConflictError("competition is not running", detail=str(competition["status"]))
        check_placing_free(conn, entry["class_id"], clean_placing, tied)
        cursor = conn.execute(
            "INSERT INTO competition_results (entry_id, class_id, placing, score_x100,"
            " prize_cents, tied, notes, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry["id"],
                entry["class_id"],
                clean_placing,
                clean_score,
                prize,
                1 if tied else 0,
                optional_text(notes, "notes"),
                stamp,
                who,
                stamp,
                who,
            ),
        )
        conn.execute(
            "UPDATE competition_entries SET status = ?, updated_at = ?, updated_by = ?"
            " WHERE id = ?",
            (goal, stamp, who, entry["id"]),
        )
        detail: dict[str, object] = {
            "outcome": goal,
            "placing": clean_placing,
            "prize_cents": prize,
        }
        audit(conn, who, "competition.result_record", str(entry["ref"]), detail, stamp)
        result_id = cursor.lastrowid
    rows = store.query(f"{_RESULT_SELECT} WHERE r.id = ?", (result_id,))
    return result_view(rows[0])
