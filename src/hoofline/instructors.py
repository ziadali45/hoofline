"""Instructors (migration 45): identity, hourly rate, lifecycle.

An instructor is ``active`` or ``inactive``; only active instructors
take new lessons. Pay accrual lives in :mod:`hoofline.lesson_report`.
"""

from __future__ import annotations

from hoofline.lesson_common import (
    INSTRUCTOR_STATUSES,
    INSTRUCTOR_TRANSITIONS,
    audit,
    check_transition,
    fetch_ref,
    instructor_view,
    paged,
    total,
)
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_money_cents,
    require_text,
)


def add_instructor(
    store: Store,
    *,
    actor: str,
    name: str,
    qualifications: str | None,
    hourly_cents: int,
) -> dict[str, object]:
    """Create an active instructor with a fresh ``INS-`` reference."""
    who = require_actor(actor)
    clean_name = require_text(name, "name", max_length=120)
    clean_quals = optional_text(qualifications, "qualifications")
    hourly = require_money_cents(hourly_cents, "hourly_cents")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        ref = new_reference("INS")
        conn.execute(
            "INSERT INTO instructors (ref, name, qualifications, hourly_cents, status,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (ref, clean_name, clean_quals, hourly, stamp, who, stamp, who),
        )
        audit(conn, who, "instructor.add", ref, {"name": clean_name}, stamp)
        row = fetch_ref(conn, "instructor", ref)
    return instructor_view(row)
