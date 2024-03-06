"""Horse measurements, flags, and notes (migrations 18-19).

Weight is integer kg x10, never a float; condition is the 1-9 scale.
Flags are soft state: clearing stamps who/when, never deletes.
"""

from __future__ import annotations

from datetime import date

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horses import audit_horse, date_not_future, ensure_not_deceased
from hoofline.horses import fetch_horse, resolve_today
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int, require_text

FLAG_KINDS = ("isolation", "medical", "behaviour", "feeding", "other")
MEASURE_SORTABLE = ("measured_on", "weight_kg_x10", "condition_score")


def present_measurement(row: dict[str, object]) -> dict[str, object]:
    """Add the exact ``weight_kg`` text form of the stored x10 integer."""
    x10 = int(str(row["weight_kg_x10"]))
    return {**row, "weight_kg": f"{x10 // 10}.{x10 % 10}"}


def add_measurement(
    store: Store, ref: str, *, actor: str, measured_on: str,
    weight_kg_x10: int, condition_score: int, today: date | None = None,
) -> dict[str, object]:
    """Record one weighing; dates before birth or in future are rejected."""
    who = require_actor(actor)
    measured = date_not_future(measured_on, "measured_on", resolve_today(today))
    weight = require_int(weight_kg_x10, "weight_kg_x10", minimum=500, maximum=20000)
    score = require_int(condition_score, "condition_score", minimum=1, maximum=9)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, ref)
        ensure_not_deceased(horse, "be measured")
        if measured < str(horse["birth_date"]):
            raise ValidationError("measured_on is before birth_date", detail=measured)
        cursor = conn.execute(
            "INSERT INTO horse_measurements (horse_id, measured_on, weight_kg_x10,"
            " condition_score, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (horse["id"], measured, weight, score, stamp, who, stamp, who),
        )
        audit_horse(conn, who, "horse.measure.add", horse,
                    {"measured_on": measured, "weight_kg_x10": weight,
                     "condition_score": score}, stamp)
        row = conn.execute("SELECT * FROM horse_measurements WHERE id = ?",
                           (cursor.lastrowid,)).fetchone()
    return present_measurement(dict(row))
