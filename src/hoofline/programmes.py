"""Vaccination and worming programmes: one generic engine.

Migrations 43-44 give both domains the same shape (programme with
interval/last/next-due plus dose records), so the rules live once
here and :mod:`hoofline.vaccinations` supplies the per-domain
fields. Recording a dose advances ``next_due_on`` by the interval
from ``given_on`` -- never from the old due date, so late doses do
not accumulate drift debt. Due means ``next_due_on <= today +
window`` (boundary inclusive); overdue means ``next_due_on <
today``. Both ``today`` and the window are explicit parameters.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import timedelta

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.health_common import (
    add_days,
    audit,
    interval_days,
    meta_view,
    paged,
    window_days,
    yard_date,
)
from hoofline.health_common import horse_id as _horse_id
from hoofline.records import Page, utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor, require_text


@dataclass(frozen=True)
class ProgrammeKind:
    """Table/label names for one programme domain."""

    stem: str  # vaccination | worming
    label: str  # vaccine | product

    @property
    def programmes(self) -> str:
        return f"{self.stem}_programmes"

    @property
    def records(self) -> str:
        return f"{self.stem}_records"
