"""Visits and health records: public facade (migrations 40-44).

Implementation: professionals, visits, visit_completion,
health_events, programmes, vaccinations, health_metrics modules.
See ``docs/visits-health.md`` for the rules.
"""

from __future__ import annotations

from hoofline.health_common import (
    EVENT_KINDS,
    PRO_KINDS,
    PRO_STATUSES,
    VISIT_KINDS,
    VISIT_STATUSES,
    VISIT_TRANSITIONS,
)
from hoofline.health_events import add_event, list_events
from hoofline.health_metrics import health_due, health_metrics
from hoofline.professionals import (
    add_professional,
    archive_professional,
    get_professional,
    list_professionals,
    update_professional,
)
from hoofline.vaccinations import (
    archive_vacc_programme,
    archive_worm_programme,
    list_vacc_programmes,
    list_vacc_records,
    list_worm_programmes,
    list_worm_records,
    record_vaccination,
    record_worming,
    set_vacc_programme,
    set_worm_programme,
    vacc_due,
    worm_due,
)
from hoofline.visit_completion import complete_visit
from hoofline.visits import (
    cancel_visit,
    confirm_visit,
    get_visit,
    list_visits,
    no_show_visit,
    reschedule_visit,
    schedule_visit,
)

__all__ = [
    "EVENT_KINDS",
    "PRO_KINDS",
    "PRO_STATUSES",
    "VISIT_KINDS",
    "VISIT_STATUSES",
    "VISIT_TRANSITIONS",
    "add_event",
    "add_professional",
    "archive_professional",
    "archive_vacc_programme",
    "archive_worm_programme",
    "cancel_visit",
    "complete_visit",
    "confirm_visit",
    "get_professional",
    "get_visit",
    "health_due",
    "health_metrics",
    "list_events",
    "list_professionals",
    "list_vacc_programmes",
    "list_vacc_records",
    "list_visits",
    "list_worm_programmes",
    "list_worm_records",
    "no_show_visit",
    "record_vaccination",
    "record_worming",
    "reschedule_visit",
    "schedule_visit",
    "set_vacc_programme",
    "set_worm_programme",
    "update_professional",
    "vacc_due",
    "worm_due",
]
