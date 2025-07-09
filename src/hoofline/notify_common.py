"""Shared helpers for notifications & reminders (migrations 75-79).

Generation is idempotent via ``dedupe_key = rule|entity|due_date``:
re-running a sweep creates zero duplicates. Delivery is recorded,
not performed, for email/sms/webhook until a transport is configured
-- the notification stays ``queued`` with an explicit reason, never
fake-sent. Failed deliveries retry after +1h, +6h, +24h, then go
``dead``. Every mutation runs in a ``BEGIN IMMEDIATE`` transaction
with its audit entry in the same commit, and money mentioned in a
message body is integer USD cents. See ``docs/notifications.md``.
"""

from __future__ import annotations

import re
import sqlite3

from hoofline.errors import NotFoundError, ValidationError
from hoofline.lesson_common import check_transition, format_stamp, meta, parse_stamp, stamp
from hoofline.store import append_audit
from hoofline.validation import require_text

__all__ = ["check_transition", "format_stamp", "meta", "parse_stamp", "stamp"]

EVENTS = (
    "invoice_due", "invoice_overdue", "vaccination_due", "worming_due",
    "visit_tomorrow", "lesson_tomorrow", "passport_expiry", "stock_reorder",
    "tack_fit_due", "loan_overdue", "contract_notice_end",
)
CHANNELS = ("log", "email", "sms", "webhook")
STATUSES = ("queued", "sent", "failed", "dead", "suppressed")
DELIVERY_RESULTS = ("sent", "failed", "suppressed", "no_transport")
# Explicit state machine: any pair not listed is a ConflictError.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "queued": ("sent", "failed", "suppressed"),
    "failed": ("queued", "dead", "suppressed"),
    "sent": (),
    "dead": ("queued",),
    "suppressed": (),
}
MAX_LEAD_DAYS = 365
# Hours to wait before retry 1, 2, 3; a fourth failure goes dead.
RETRY_HOURS = (1, 6, 24)
MAX_ATTEMPTS = len(RETRY_HOURS) + 1
_CODE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,40}$")


def audit(conn: sqlite3.Connection, actor: str, action: str, entity_id: str,
          detail: dict[str, object], at: str) -> None:
    """Audit one notification mutation inside its transaction."""
    append_audit(conn, actor=actor, action=action, entity_type="notification",
                 entity_id=entity_id, detail=detail, at=at)
