"""Delivery (migration 77): send pending, retry, suppress.

The ``log`` channel is delivered by writing the delivery row itself.
Email/sms/webhook have no configured transport in this build: those
notifications stay ``queued`` with an explicit ``no_transport``
delivery record -- never fake-sent. A caller may inject a transport
callable (tests, a future SMTP/webhook adapter); its failures retry
after +1h, +6h, +24h and then go ``dead``. A rule disabled before
send suppresses its queued notifications.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import timedelta

from hoofline.notify_common import (
    MAX_ATTEMPTS, RETRY_HOURS, audit, check_transition, format_stamp,
    notification_view, parse_stamp, stamp, TRANSITIONS,
)
from hoofline.store import Store
from hoofline.validation import require_actor, require_int, require_text

Transport = Callable[[dict[str, object]], str]


def record_delivery(conn: sqlite3.Connection, *, notification_id: int, actor: str,
                    result: str, detail: str, at: str) -> None:
    """Append one delivery attempt row inside the transaction."""
    conn.execute(
        "INSERT INTO notification_deliveries (notification_id, attempted_at, actor,"
        " result, detail, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (notification_id, at, actor, result, require_text(detail, "detail", max_length=500),
         at, actor, at, actor))


def _move(conn: sqlite3.Connection, row: dict[str, object], *, actor: str, target: str,
          detail: str, at: str, attempts: int, next_attempt: str | None,
          sent_at: str | None = None) -> None:
    """Transition one notification, recording detail and attempts."""
    check_transition(TRANSITIONS, "notification", str(row["status"]), target)
    conn.execute(
        "UPDATE notifications SET status = ?, attempt_count = ?, next_attempt_at = ?,"
        " last_detail = ?, sent_at = COALESCE(?, sent_at), updated_at = ?,"
        " updated_by = ? WHERE id = ?",
        (target, attempts, next_attempt, detail, sent_at, at, actor, row["id"]))
    audit(conn, actor, f"notify.{target}", str(row["ref"]),
          {"channel": str(row["channel"]), "attempts": attempts, "detail": detail}, at)
