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
    DELIVERY_RESULTS,
    MAX_ATTEMPTS,
    RETRY_HOURS,
    TRANSITIONS,
    audit,
    check_transition,
    delivery_view,
    fetch,
    format_stamp,
    notification_view,
    parse_stamp,
    stamp,
)
from hoofline.records import Page, page_of, paged, total
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int, require_text

Transport = Callable[[dict[str, object]], str]


def record_delivery(
    conn: sqlite3.Connection, *, notification_id: int, actor: str, result: str, detail: str, at: str
) -> None:
    """Append one delivery attempt row inside the transaction."""
    conn.execute(
        "INSERT INTO notification_deliveries (notification_id, attempted_at, actor,"
        " result, detail, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            notification_id,
            at,
            actor,
            result,
            require_text(detail, "detail", max_length=500),
            at,
            actor,
            at,
            actor,
        ),
    )


def _move(
    conn: sqlite3.Connection,
    row: dict[str, object],
    *,
    actor: str,
    target: str,
    detail: str,
    at: str,
    attempts: int,
    next_attempt: str | None,
    sent_at: str | None = None,
) -> None:
    """Transition one notification, recording detail and attempts."""
    check_transition(TRANSITIONS, "notification", str(row["status"]), target)
    conn.execute(
        "UPDATE notifications SET status = ?, attempt_count = ?, next_attempt_at = ?,"
        " last_detail = ?, sent_at = COALESCE(?, sent_at), updated_at = ?,"
        " updated_by = ? WHERE id = ?",
        (target, attempts, next_attempt, detail, sent_at, at, actor, row["id"]),
    )
    audit(
        conn,
        actor,
        f"notify.{target}",
        str(row["ref"]),
        {"channel": str(row["channel"]), "attempts": attempts, "detail": detail},
        at,
    )


def _attempt(
    conn: sqlite3.Connection,
    row: dict[str, object],
    *,
    actor: str,
    at: str,
    transport: Transport | None,
) -> str:
    """Attempt one queued notification; returns the outcome name."""
    attempts = int(str(row["attempt_count"]))

    def record(result: str, detail: str) -> None:
        record_delivery(
            conn,
            notification_id=int(str(row["id"])),
            actor=actor,
            result=result,
            detail=detail,
            at=at,
        )

    def move_to(
        target: str,
        detail: str,
        *,
        attempt_count: int,
        next_attempt: str | None,
        sent_at: str | None = None,
        source: dict[str, object] | None = None,
    ) -> None:
        _move(
            conn,
            source if source is not None else row,
            actor=actor,
            target=target,
            detail=detail,
            at=at,
            attempts=attempt_count,
            next_attempt=next_attempt,
            sent_at=sent_at,
        )

    rule = conn.execute(
        "SELECT enabled FROM notification_rules WHERE code = ?", (row["rule_code"],)
    ).fetchone()
    if rule is None or not int(rule[0]):
        detail = f"rule {row['rule_code']} disabled before send"
        record("suppressed", detail)
        move_to("suppressed", detail, attempt_count=attempts, next_attempt=None)
        return "suppressed"
    if row["channel"] != "log" and transport is None:
        detail = f"no transport configured for {row['channel']}; stays queued"
        record("no_transport", detail)
        conn.execute(
            "UPDATE notifications SET last_detail = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (detail, at, actor, row["id"]),
        )
        audit(
            conn,
            actor,
            "notify.no_transport",
            str(row["ref"]),
            {"channel": str(row["channel"])},
            at,
        )
        return "no_transport"
    try:
        if row["channel"] == "log":
            detail = "written to yard log"
        else:
            assert transport is not None  # non-log without transport returned above
            detail = require_text(transport(notification_view(row)), "detail", max_length=500)
    except Exception as exc:  # transport failure is data, recorded below
        attempts += 1
        detail = f"{type(exc).__name__}: {exc}"[:500]
        record("failed", detail)
        if attempts >= MAX_ATTEMPTS:
            move_to("failed", detail, attempt_count=attempts, next_attempt=None)
            dead = {**row, "status": "failed"}
            move_to("dead", detail, attempt_count=attempts, next_attempt=None, source=dead)
            return "dead"
        retry_at = format_stamp(parse_stamp(at, "at") + timedelta(hours=RETRY_HOURS[attempts - 1]))
        _move(
            conn,
            row,
            actor=actor,
            target="failed",
            detail=detail,
            at=at,
            attempts=attempts,
            next_attempt=retry_at,
        )
        return "failed"
    record("sent", detail)
    _move(
        conn,
        row,
        actor=actor,
        target="sent",
        detail=detail,
        at=at,
        attempts=attempts + 1,
        next_attempt=None,
        sent_at=at,
    )
    return "sent"


def send_pending(
    store: Store,
    *,
    actor: str,
    at: str | None = None,
    limit: int = 50,
    transport: Transport | None = None,
) -> dict[str, object]:
    """Attempt due queued notifications, requeueing due failures first.

    ``limit`` bounds one pass (1-500, never clamped). Outcomes are
    counted and listed by ref: sent, failed, dead, suppressed, and
    no_transport (still queued, explicitly not sent).
    """
    who, moment = require_actor(actor), stamp(at)
    batch = require_int(limit, "limit", minimum=1, maximum=500)
    counts = {"sent": 0, "failed": 0, "dead": 0, "suppressed": 0, "no_transport": 0}
    refs: dict[str, list[str]] = {name: [] for name in counts}
    with store.transaction() as conn:
        due_failed = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM notifications WHERE status = 'failed'"
                " AND next_attempt_at IS NOT NULL AND next_attempt_at <= ?"
                " ORDER BY next_attempt_at, id LIMIT ?",
                (moment, batch),
            )
        ]
        for row in due_failed:
            _move(
                conn,
                row,
                actor=who,
                target="queued",
                detail=str(row["last_detail"] or "retry due"),
                at=moment,
                attempts=int(str(row["attempt_count"])),
                next_attempt=None,
            )
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM notifications WHERE status = 'queued'"
                " AND (next_attempt_at IS NULL OR next_attempt_at <= ?)"
                " ORDER BY due_at, id LIMIT ?",
                (moment, batch),
            )
        ]
        for row in rows:
            outcome = _attempt(conn, row, actor=who, at=moment, transport=transport)
            counts[outcome] += 1
            refs[outcome].append(str(row["ref"]))
        audit(
            conn,
            who,
            "notify.send_pending",
            "all",
            {**counts, "requeued": len(due_failed), "attempted": len(rows)},
            moment,
        )
    return {
        "at": moment,
        "requeued": len(due_failed),
        "attempted": len(rows),
        **counts,
        "refs": refs,
    }


def suppress_notification(
    store: Store, *, actor: str, ref: str, reason: str, at: str | None = None
) -> dict[str, object]:
    """Suppress one queued/failed notification with a recorded reason."""
    who, moment = require_actor(actor), stamp(at)
    detail = require_text(reason, "reason", max_length=500)
    with store.transaction() as conn:
        row = fetch(conn, "notification", require_text(ref, "ref", max_length=20))
        record_delivery(
            conn,
            notification_id=int(str(row["id"])),
            actor=who,
            result="suppressed",
            detail=detail,
            at=moment,
        )
        _move(
            conn,
            row,
            actor=who,
            target="suppressed",
            detail=detail,
            at=moment,
            attempts=int(str(row["attempt_count"])),
            next_attempt=None,
        )
        updated = fetch(conn, "notification", str(row["ref"]))
    return notification_view(updated)


def retry_notification(
    store: Store, *, actor: str, ref: str, at: str | None = None
) -> dict[str, object]:
    """Manually requeue a failed/dead notification, attempts reset."""
    who, moment = require_actor(actor), stamp(at)
    with store.transaction() as conn:
        row = fetch(conn, "notification", require_text(ref, "ref", max_length=20))
        _move(
            conn,
            row,
            actor=who,
            target="queued",
            detail="manual retry",
            at=moment,
            attempts=0,
            next_attempt=None,
        )
        updated = fetch(conn, "notification", str(row["ref"]))
    return notification_view(updated)


_SORTS = {"attempted_at": "d.attempted_at", "result": "d.result", "id": "d.id"}


def list_deliveries(
    store: Store,
    *,
    page: Page,
    sort: str = "attempted_at",
    ref: str | None = None,
    result: str | None = None,
) -> dict[str, object]:
    """Paged delivery attempts, optionally for one notification."""
    clauses: list[str] = []
    params: list[object] = []
    if ref is not None:
        clauses.append("n.ref = ?")
        params.append(require_text(ref, "ref", max_length=20))
    if result is not None:
        clauses.append("d.result = ?")
        params.append(require_choice(result, "result", DELIVERY_RESULTS))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    join = "notification_deliveries d JOIN notifications n ON n.id = d.notification_id"
    rows = paged(
        store,
        select="SELECT d.*, n.ref AS notification_ref",
        from_where=f"{join}{where}",
        params=tuple(params),
        order="d.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, f"{join}{where}", tuple(params))
    return page_of([delivery_view(row) for row in rows], count, page)
