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
from collections.abc import Callable

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.lesson_common import (
    check_transition,
    format_stamp,
    meta,
    paged,
    parse_stamp,
    stamp,
    total,
)
from hoofline.records import Page, page_of
from hoofline.store import Store, append_audit
from hoofline.validation import require_bool, require_text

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


def rule_code(value: str) -> str:
    """Normalize a rule/schedule code: upper case, letters/digits/-/_."""
    cleaned = require_text(value, "code", max_length=41).upper()
    if not _CODE.match(cleaned):
        raise ValidationError("code must be letters, digits, dashes, underscores",
                              detail=cleaned)
    return cleaned


def dedupe_key(rule: str, entity_type: str, entity_id: str, due_date: str) -> str:
    """The idempotence key: ``rule|entity|due_date`` (design section 14)."""
    parts = [rule_code(rule), require_text(entity_type, "entity_type", max_length=40),
             require_text(entity_id, "entity_id", max_length=80),
             require_text(due_date, "due_date", max_length=40)]
    if any("|" in part for part in parts):
        raise ValidationError("dedupe key parts must not contain '|'", detail="|".join(parts))
    return "|".join(parts)


_TABLES = {"rule": "notification_rules", "notification": "notifications",
           "schedule": "reminder_schedules", "digest": "digests"}
_KEYS = {"rule": "code", "notification": "ref", "schedule": "code", "digest": "period"}


def fetch(conn: sqlite3.Connection, entity: str, key: str) -> dict[str, object]:
    cleaned = require_text(key, f"{entity} key", max_length=80)
    row = conn.execute(
        f"SELECT * FROM {_TABLES[entity]} WHERE {_KEYS[entity]} = ?", (cleaned,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=cleaned)
    return dict(row)


def rule_view(row: dict[str, object]) -> dict[str, object]:
    return {"id": int(str(row["id"])), "code": str(row["code"]),
            "event": str(row["event"]), "channel": str(row["channel"]),
            "lead_days": int(str(row["lead_days"])),
            "enabled": bool(int(str(row["enabled"]))),
            "description": row["description"], **meta(row)}


def notification_view(row: dict[str, object]) -> dict[str, object]:
    return {"id": int(str(row["id"])), "ref": str(row["ref"]),
            "rule_code": str(row["rule_code"]), "event": str(row["event"]),
            "channel": str(row["channel"]), "entity_type": str(row["entity_type"]),
            "entity_id": str(row["entity_id"]), "recipient": str(row["recipient"]),
            "subject": str(row["subject"]), "body": str(row["body"]),
            "due_at": str(row["due_at"]), "status": str(row["status"]),
            "dedupe_key": str(row["dedupe_key"]),
            "attempt_count": int(str(row["attempt_count"])),
            "next_attempt_at": row["next_attempt_at"],
            "last_detail": row["last_detail"], "sent_at": row["sent_at"], **meta(row)}


def schedule_view(row: dict[str, object]) -> dict[str, object]:
    return {"id": int(str(row["id"])), "code": str(row["code"]),
            "cron_like": str(row["cron_like"]), "last_run_at": row["last_run_at"],
            "enabled": bool(int(str(row["enabled"]))),
            "description": row["description"], **meta(row)}


def delivery_view(row: dict[str, object]) -> dict[str, object]:
    return {"id": int(str(row["id"])), "notification_id": int(str(row["notification_id"])),
            "notification_ref": row.get("notification_ref"),
            "attempted_at": str(row["attempted_at"]), "actor": str(row["actor"]),
            "result": str(row["result"]), "detail": str(row["detail"]), **meta(row)}


def digest_view(row: dict[str, object]) -> dict[str, object]:
    counts = {f"{name}_count": int(str(row[f"{name}_count"]))
              for name in ("total", "queued", "sent", "failed", "dead", "suppressed")}
    return {"id": int(str(row["id"])), "period": str(row["period"]),
            "period_start": str(row["period_start"]), "period_end": str(row["period_end"]),
            "generated_at": str(row["generated_at"]),
            "generated_by": str(row["generated_by"]), **counts, "body": str(row["body"]),
            **meta(row)}


_CRON_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _cron_field(field: str, low: int, high: int) -> bool:
    base, _, step = field.partition("/")
    if step and (not step.isdigit() or int(step) < 1):
        return False
    if base == "*":
        return True
    for part in base.split(","):
        start, dash, end = part.partition("-")
        if not start.isdigit() or not low <= int(start) <= high:
            return False
        if dash and (not end.isdigit() or not int(start) <= int(end) <= high):
            return False
    return True


def cron_like(value: str) -> str:
    """Validate a 5-field cron-like expression; never repair it."""
    cleaned = require_text(value, "cron_like", max_length=80)
    fields = cleaned.split()
    if len(fields) != 5 or not all(
            _cron_field(f, lo, hi) for f, (lo, hi) in zip(fields, _CRON_BOUNDS, strict=True)):
        raise ValidationError("cron_like must be 5 fields: minute hour day month weekday",
                              detail=cleaned)
    return " ".join(fields)


def toggle_enabled(conn: sqlite3.Connection, *, entity: str, code: str, enabled: bool,
                   actor: str, at: str) -> dict[str, object]:
    """Flip a rule/schedule enabled flag, audited; same state conflicts."""
    require_bool(enabled, "enabled")
    row = fetch(conn, entity, code)
    if bool(int(str(row["enabled"]))) == enabled:
        raise ConflictError(f"{entity} already {'enabled' if enabled else 'disabled'}",
                            detail=code)
    conn.execute(
        f"UPDATE {_TABLES[entity]} SET enabled = ?, updated_at = ?, updated_by = ?"
        f" WHERE {_KEYS[entity]} = ?", (int(enabled), at, actor, code))
    audit(conn, actor, f"notify.{entity}.{'enable' if enabled else 'disable'}",
          code, {"enabled": enabled}, at)
    return fetch(conn, entity, code)


def filtered_page(store: Store, *, table: str, clauses: list[str],
                  params: list[object], page: Page, sort: str,
                  sorts: dict[str, str],
                  view: Callable[[dict[str, object]], dict[str, object]],
                  ) -> dict[str, object]:
    """One filtered, allow-list-sorted page; shared by every list."""
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = paged(store, select="SELECT *", from_where=f"{table}{where}",
                 params=tuple(params), order="id", page=page, sort=sort, sorts=sorts)
    return page_of([view(row) for row in rows],
                   total(store, f"{table}{where}", tuple(params)), page)
