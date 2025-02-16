"""Lessons & instructors: public facade over the lesson modules.

Implementation lives in :mod:`hoofline.instructors`,
:mod:`hoofline.lesson_types`, :mod:`hoofline.lessons` (booking),
:mod:`hoofline.lesson_lifecycle`, :mod:`hoofline.lesson_packages`,
and :mod:`hoofline.lesson_report`; see ``docs/lessons.md``.
"""

from __future__ import annotations

from hoofline.instructors import (
    add_instructor,
    get_instructor,
    list_instructors,
    set_instructor_status,
)
from hoofline.lesson_common import (
    CANCEL_REFUND_HOURS,
    CREDIT_STATES,
    INSTRUCTOR_STATUSES,
    INSTRUCTOR_TRANSITIONS,
    LESSON_STATUSES,
    LESSON_TRANSITIONS,
)
from hoofline.lesson_lifecycle import (
    add_rider,
    cancel_lesson,
    complete_lesson,
    list_lessons,
    no_show_lesson,
    note_lesson,
)
from hoofline.lesson_packages import list_packages, package_balance, sell_package
from hoofline.lesson_report import instructor_pay, lesson_health, lesson_metrics
from hoofline.lesson_types import get_lesson_type, list_lesson_types, set_lesson_type
from hoofline.lessons import RiderInput, book_lesson, get_lesson

__all__ = [
    "CANCEL_REFUND_HOURS",
    "CREDIT_STATES",
    "INSTRUCTOR_STATUSES",
    "INSTRUCTOR_TRANSITIONS",
    "LESSON_STATUSES",
    "LESSON_TRANSITIONS",
    "RiderInput",
    "add_instructor",
    "add_rider",
    "book_lesson",
    "cancel_lesson",
    "complete_lesson",
    "get_instructor",
    "get_lesson",
    "get_lesson_type",
    "instructor_pay",
    "lesson_health",
    "lesson_metrics",
    "list_instructors",
    "list_lesson_types",
    "list_lessons",
    "list_packages",
    "no_show_lesson",
    "note_lesson",
    "package_balance",
    "sell_package",
    "set_instructor_status",
    "set_lesson_type",
]
