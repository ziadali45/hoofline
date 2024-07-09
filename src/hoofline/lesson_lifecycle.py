"""Lesson lifecycle: complete, no-show, cancel, notes, listing.

Cancellation refunds a reserved package credit when it happens at
least 24h before start; inside 24h the credit is forfeited unless
``--waive`` is passed with a reason (audited). Completion and
no-show finalize the credit as consumed.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from hoofline.errors import ConflictError, ValidationError
from hoofline.lesson_common import (
    CANCEL_REFUND_HOURS,
    LESSON_STATUSES,
    LESSON_TRANSITIONS,
    audit,
    check_transition,
    paged,
    parse_stamp,
    stamp,
    total,
)
from hoofline.lesson_packages import refund_credit
from hoofline.lessons import _SELECT, _row_conn, _view
from hoofline.records import Page, page_of
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_choice, require_text


def _finish(
    store: Store, *, actor: str, ref: str, target: str, at: str | None
) -> dict[str, object]:
    who, stamp_now = require_actor(actor), stamp(at)
    with store.transaction() as conn:
        lesson = _row_conn(conn, ref)
        check_transition(LESSON_TRANSITIONS, "lesson", str(lesson["status"]), target)
        credit = "consumed" if lesson["credit_state"] == "reserved" else lesson["credit_state"]
        conn.execute(
            "UPDATE lessons SET status = ?, credit_state = ?, updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (target, credit, stamp_now, who, lesson["id"]),
        )
        audit(conn, who, f"lesson.{target}", str(lesson["ref"]), {}, stamp_now)
        return _view(conn, _row_conn(conn, ref))


def complete_lesson(
    store: Store, *, actor: str, ref: str, at: str | None = None
) -> dict[str, object]:
    return _finish(store, actor=actor, ref=ref, target="completed", at=at)


def no_show_lesson(
    store: Store, *, actor: str, ref: str, at: str | None = None
) -> dict[str, object]:
    """No-show keeps the package credit consumed."""
    return _finish(store, actor=actor, ref=ref, target="no_show", at=at)


def cancel_lesson(
    store: Store,
    *,
    actor: str,
    ref: str,
    at: str | None = None,
    reason: str | None = None,
    waive: bool = False,
) -> dict[str, object]:
    """Cancel a booked lesson under the 24h package-credit rule."""
    who, stamp_now = require_actor(actor), stamp(at)
    clean_reason = optional_text(reason, "reason")
    if waive and clean_reason is None:
        raise ValidationError("--waive requires a reason")
    with store.transaction() as conn:
        lesson = _row_conn(conn, ref)
        check_transition(LESSON_TRANSITIONS, "lesson", str(lesson["status"]), "cancelled")
        starts = parse_stamp(str(lesson["starts_at"]), "starts_at")
        cancelled_at = parse_stamp(stamp_now, "at")
        refundable = cancelled_at <= starts - timedelta(hours=CANCEL_REFUND_HOURS)
        credit = str(lesson["credit_state"])
        if waive and (credit != "reserved" or refundable):
            raise ValidationError("--waive only applies to a forfeited package credit")
        if credit == "reserved":
            if refundable or waive:
                refund_credit(
                    conn, int(str(lesson["package_id"])), stamp=stamp_now, actor=who
                )
                credit = "refunded"
            else:
                credit = "forfeited"
        conn.execute(
            "UPDATE lessons SET status = 'cancelled', credit_state = ?,"
            " cancel_reason = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (credit, clean_reason, stamp_now, who, lesson["id"]),
        )
        detail = {"credit_state": credit, "waived": waive, "reason": clean_reason}
        audit(conn, who, "lesson.cancelled", str(lesson["ref"]), detail, stamp_now)
        return _view(conn, _row_conn(conn, ref))


def note_lesson(
    store: Store, *, actor: str, ref: str, notes: str
) -> dict[str, object]:
    """Set notes; the one mutation allowed on terminal lessons."""
    who, clean = require_actor(actor), require_text(notes, "notes")
    stamp_now = stamp(None)
    with store.transaction() as conn:
        lesson = _row_conn(conn, ref)
        conn.execute(
            "UPDATE lessons SET notes = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (clean, stamp_now, who, lesson["id"]),
        )
        audit(conn, who, "lesson.note", str(lesson["ref"]), {}, stamp_now)
        return _view(conn, _row_conn(conn, ref))


_SORTS = {"ref": "l.ref", "starts_at": "l.starts_at", "status": "l.status"}


def list_lessons(
    store: Store,
    *,
    page: Page,
    sort: str = "starts_at",
    status: str | None = None,
    instructor_ref: str | None = None,
) -> dict[str, object]:
    """Paged lessons with optional status/instructor filters."""
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("l.status = ?")
        params.append(require_choice(status, "status", LESSON_STATUSES))
    if instructor_ref is not None:
        clauses.append("i.ref = ?")
        params.append(require_text(instructor_ref, "instructor ref", max_length=20))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    from_where = (
        "lessons l JOIN lesson_types t ON t.id = l.type_id"
        " JOIN instructors i ON i.id = l.instructor_id"
        " LEFT JOIN horses h ON h.id = l.horse_id"
        f" LEFT JOIN lesson_packages p ON p.id = l.package_id{where}"
    )
    rows = paged(
        store,
        select=_SELECT.split(" FROM ")[0],
        from_where=from_where,
        params=tuple(params),
        order="l.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    with store.transaction() as conn:
        views = [_view(conn, row) for row in rows]
    return page_of(views, total(store, from_where, tuple(params)), page)
