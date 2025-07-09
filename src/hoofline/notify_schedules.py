"""Reminder schedules (migration 78): named sweeps an operator runs.

A schedule is a code plus a validated 5-field cron-like expression.
Hoofline records ``last_run_at`` when a sweep names the schedule; it
does not run a daemon -- an external timer (cron/systemd) invokes
``notify sweep --schedule CODE`` and the sweep itself is idempotent,
so a double invocation creates zero duplicates.
"""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.lesson_common import paged, total
from hoofline.notify_common import audit, cron_like, fetch, rule_code, schedule_view, stamp
from hoofline.records import Page, page_of
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_bool


def set_schedule(store: Store, *, actor: str, code: str, cron: str,
                 enabled: bool = True, description: str | None = None,
                 at: str | None = None) -> dict[str, object]:
    """Create or replace schedule ``code``; last_run_at is preserved."""
    who, clean = require_actor(actor), rule_code(code)
    clean_cron, flag = cron_like(cron), require_bool(enabled, "enabled")
    note, moment = optional_text(description, "description", max_length=300), stamp(at)
    with store.transaction() as conn:
        exists = conn.execute(
            "SELECT id FROM reminder_schedules WHERE code = ?", (clean,)).fetchone()
        if exists is None:
            conn.execute(
                "INSERT INTO reminder_schedules (code, cron_like, enabled, description,"
                " created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (clean, clean_cron, int(flag), note, moment, who, moment, who))
            action = "notify.schedule.create"
        else:
            conn.execute(
                "UPDATE reminder_schedules SET cron_like = ?, enabled = ?,"
                " description = ?, updated_at = ?, updated_by = ? WHERE code = ?",
                (clean_cron, int(flag), note, moment, who, clean))
            action = "notify.schedule.update"
        audit(conn, who, action, clean, {"cron_like": clean_cron, "enabled": flag}, moment)
        row = fetch(conn, "schedule", clean)
    return schedule_view(row)


def get_schedule(store: Store, code: str) -> dict[str, object]:
    with store.transaction() as conn:
        return schedule_view(fetch(conn, "schedule", rule_code(code)))


_SORTS = {"code": "code", "cron_like": "cron_like", "last_run_at": "last_run_at",
          "created_at": "created_at"}


def list_schedules(store: Store, *, page: Page, sort: str = "code",
                   enabled: bool | None = None) -> dict[str, object]:
    """Paged schedules; exact enabled filter, allow-list sort."""
    where, params = "", ()
    if enabled is not None:
        where = " WHERE enabled = ?"
        params = (int(require_bool(enabled, "enabled")),)
    rows = paged(store, select="SELECT *", from_where=f"reminder_schedules{where}",
                 params=params, order="id", page=page, sort=sort, sorts=_SORTS)
    count = total(store, f"reminder_schedules{where}", params)
    return page_of([schedule_view(row) for row in rows], count, page)


def set_schedule_enabled(store: Store, *, actor: str, code: str, enabled: bool,
                         at: str | None = None) -> dict[str, object]:
    """Enable/disable one schedule; a disabled schedule cannot sweep."""
    who, clean, moment = require_actor(actor), rule_code(code), stamp(at)
    require_bool(enabled, "enabled")
    with store.transaction() as conn:
        row = fetch(conn, "schedule", clean)
        if bool(int(str(row["enabled"]))) == enabled:
            raise ConflictError(
                f"schedule already {'enabled' if enabled else 'disabled'}", detail=clean)
        conn.execute(
            "UPDATE reminder_schedules SET enabled = ?, updated_at = ?, updated_by = ?"
            " WHERE code = ?", (int(enabled), moment, who, clean))
        audit(conn, who,
              "notify.schedule.enable" if enabled else "notify.schedule.disable",
              clean, {"enabled": enabled}, moment)
        updated = fetch(conn, "schedule", clean)
    return schedule_view(updated)
