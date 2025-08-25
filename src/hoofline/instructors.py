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
from hoofline.records import Page, page_of, unique_ref, utc_now_iso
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
        ref = unique_ref(conn, "instructors", "INS")
        conn.execute(
            "INSERT INTO instructors (ref, name, qualifications, hourly_cents, status,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (ref, clean_name, clean_quals, hourly, stamp, who, stamp, who),
        )
        audit(conn, who, "instructor.add", ref, {"name": clean_name}, stamp)
        row = fetch_ref(conn, "instructor", ref)
    return instructor_view(row)


def get_instructor(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return instructor_view(fetch_ref(conn, "instructor", ref))


_SORTS = {"ref": "ref", "name": "name", "status": "status", "hourly_cents": "hourly_cents"}


def list_instructors(
    store: Store, *, page: Page, sort: str = "name", status: str | None = None
) -> dict[str, object]:
    """Paged instructors; optional exact status filter, allow-list sort."""
    where = ""
    params: tuple[object, ...] = ()
    if status is not None:
        where = " WHERE status = ?"
        params = (require_choice(status, "status", INSTRUCTOR_STATUSES),)
    rows = paged(
        store,
        select="SELECT *",
        from_where=f"instructors{where}",
        params=params,
        order="id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, f"instructors{where}", params)
    return page_of([instructor_view(r) for r in rows], count, page)


def set_instructor_status(store: Store, *, actor: str, ref: str, status: str) -> dict[str, object]:
    """Move active <-> inactive; booked lessons are left untouched."""
    who = require_actor(actor)
    target = require_choice(status, "status", INSTRUCTOR_STATUSES)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "instructor", ref)
        check_transition(INSTRUCTOR_TRANSITIONS, "instructor", str(row["status"]), target)
        conn.execute(
            "UPDATE instructors SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (target, stamp, who, row["id"]),
        )
        audit(conn, who, f"instructor.{target}", str(row["ref"]), {}, stamp)
        updated = fetch_ref(conn, "instructor", str(row["ref"]))
    return instructor_view(updated)
