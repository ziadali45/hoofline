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
