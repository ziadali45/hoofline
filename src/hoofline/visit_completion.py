"""Completing and rescheduling visits (migration 41).

Completion records findings and explicit USD-cent cost, computes
``next_due_on`` from the completion date plus an explicit interval
(or validates an explicit date against it), and with ``bill`` plus
an explicit owner records a ``pending_invoice`` amount: billing
(group 5) has not merged, so no invoice row is invented here.
"""

from __future__ import annotations

from datetime import datetime

from hoofline.errors import ValidationError
from hoofline.health_common import (
    MAX_DURATION_MIN,
    VISIT_TRANSITIONS,
    add_days,
    audit,
    check_transition,
    row_by_ref,
    yard_date,
)
from hoofline.health_common import interval_days as _interval_days
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_datetime,
    require_actor,
    require_int,
    require_money_cents,
    require_text,
)
from hoofline.visits import _insert_visit, visit_view
