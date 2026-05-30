"""The reminder sweep: enabled rules -> queued notifications.
One ``BEGIN IMMEDIATE`` transaction evaluates every enabled rule,
inserts candidates under the dedupe key (collisions counted as
skipped), stamps a named schedule, and audits the run.
"""

from __future__ import annotations

from datetime import date

from hoofline.errors import ConflictError
from hoofline.notify_common import audit, dedupe_key, fetch, rule_code, stamp
from hoofline.notify_queue import insert_notification
from hoofline.notify_sources import candidates_for
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor


def sweep(
    store: Store,
    *,
    actor: str,
    today: str | None = None,
    schedule: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Run every enabled rule for ``today`` (default: UTC today)."""
    who, moment = require_actor(actor), stamp(at)
    day = parse_iso_date(today, "today") if today is not None else moment[:10]
    clean_schedule = rule_code(schedule) if schedule is not None else None
    per_rule: list[dict[str, object]] = []
    created = skipped = 0
    with store.transaction() as conn:
        if clean_schedule is not None:
            row = fetch(conn, "schedule", clean_schedule)
            if not int(str(row["enabled"])):
                raise ConflictError(
                    "schedule is disabled; enable it before sweeping", detail=clean_schedule
                )
        rules = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM notification_rules WHERE enabled = 1 ORDER BY code"
            )
        ]
        for rule in rules:
            candidates = candidates_for(
                conn,
                event=str(rule["event"]),
                channel=str(rule["channel"]),
                today=date.fromisoformat(day),
                lead_days=int(str(rule["lead_days"])),
            )
            made = 0
            for cand in candidates:
                key = dedupe_key(
                    str(rule["code"]), cand["entity_type"], cand["entity_id"], cand["due_date"]
                )
                made += (
                    insert_notification(
                        conn,
                        actor=who,
                        rule=rule,
                        cand=cand,
                        key=key,
                        at=moment,
                        ignore_collision=True,
                    )
                    is not None
                )
            per_rule.append(
                {
                    "rule": str(rule["code"]),
                    "event": str(rule["event"]),
                    "candidates": len(candidates),
                    "created": made,
                    "skipped": len(candidates) - made,
                }
            )
            created, skipped = created + made, skipped + len(candidates) - made
        if clean_schedule is not None:
            conn.execute(
                "UPDATE reminder_schedules SET last_run_at = ?, updated_at = ?,"
                " updated_by = ? WHERE code = ?",
                (moment, moment, who, clean_schedule),
            )
        audit(
            conn,
            who,
            "notify.sweep",
            clean_schedule or "all",
            {"today": day, "created": created, "skipped": skipped, "rules": len(rules)},
            moment,
        )
    return {
        "today": day,
        "schedule": clean_schedule,
        "rules": per_rule,
        "created": created,
        "candidates": created + skipped,
        "skipped": skipped,
    }
