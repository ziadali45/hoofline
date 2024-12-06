"""Vaccination and worming wrappers over the programme engine.

Vaccination doses carry ``batch`` and ``given_by``; worming doses
carry ``dose_mg`` (> 0) and ``weight_kg_x10`` so dose-per-weight can
be audited later. Everything else (intervals, due arithmetic,
archiving) is the shared engine in :mod:`hoofline.programmes`.
"""

from __future__ import annotations

from hoofline import programmes
from hoofline.programmes import ProgrammeKind
from hoofline.records import Page
from hoofline.store import Store
from hoofline.validation import require_int, require_text

VACCINATION = ProgrammeKind("vaccination", "vaccine")
WORMING = ProgrammeKind("worming", "product")


def set_vacc_programme(
    store: Store, *, actor: str, horse_id: int, vaccine: str,
    interval_days: int, last_on: str | None = None,
    next_due_on: str | None = None,
) -> dict[str, object]:
    return programmes.set_programme(
        store, VACCINATION, actor=actor, horse_id=horse_id,
        label_value=vaccine, interval_days=interval_days,
        last_on=last_on, next_due_on=next_due_on,
    )


def set_worm_programme(
    store: Store, *, actor: str, horse_id: int, product: str,
    interval_days: int, last_on: str | None = None,
    next_due_on: str | None = None,
) -> dict[str, object]:
    return programmes.set_programme(
        store, WORMING, actor=actor, horse_id=horse_id,
        label_value=product, interval_days=interval_days,
        last_on=last_on, next_due_on=next_due_on,
    )
