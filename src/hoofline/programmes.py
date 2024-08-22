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
    PROGRAMME_STATUSES,
    add_days,
    audit,
    meta_view,
    paged,
    window_days,
    yard_date,
)
from hoofline.health_common import horse_id as _horse_id
from hoofline.health_common import interval_days as _interval_days
from hoofline.records import Page, utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_text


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


def programme_view(kind: ProgrammeKind, row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "horse_id": int(str(row["horse_id"])),
        kind.label: str(row[kind.label]),
        "interval_days": int(str(row["interval_days"])),
        "last_on": row["last_on"],
        "next_due_on": str(row["next_due_on"]),
        "status": str(row["status"]),
        **meta_view(row),
    }


def _find(
    conn: sqlite3.Connection, kind: ProgrammeKind, horse: int, label_value: str
) -> dict[str, object] | None:
    row = conn.execute(
        f"SELECT * FROM {kind.programmes} WHERE horse_id = ? AND {kind.label} = ?",
        (horse, label_value),
    ).fetchone()
    return dict(row) if row is not None else None


def _resolve_due(
    interval: int, last_on: str | None, next_due_on: str | None
) -> tuple[str | None, str]:
    """Next due from last+interval, or explicit; both must agree."""
    last = yard_date(last_on, "last_on") if last_on is not None else None
    computed = add_days(last, interval) if last is not None else None
    if next_due_on is not None:
        explicit = yard_date(next_due_on, "next_due_on").isoformat()
        if computed is not None and computed != explicit:
            raise ValidationError(
                "next_due_on disagrees with last_on + interval_days",
                detail=f"{explicit} != {computed}",
            )
        if last is not None and explicit <= last.isoformat():
            raise ValidationError("next_due_on must be after last_on")
        return (last.isoformat() if last else None), explicit
    if computed is None or last is None:
        raise ValidationError("programme needs last_on or next_due_on")
    return last.isoformat(), computed


def set_programme(
    store: Store,
    kind: ProgrammeKind,
    *,
    actor: str,
    horse_id: int,
    label_value: str,
    interval_days: int,
    last_on: str | None = None,
    next_due_on: str | None = None,
) -> dict[str, object]:
    """Create or explicitly update one programme; reports ``created``."""
    who = require_actor(actor)
    horse = _horse_id(horse_id)
    label = require_text(label_value, kind.label, max_length=120)
    interval = _interval_days(interval_days)
    last, due = _resolve_due(interval, last_on, next_due_on)
    at = utc_now_iso()
    with store.transaction() as conn:
        existing = _find(conn, kind, horse, label)
        if existing is not None and existing["status"] != "active":
            raise ConflictError("programme is archived; it cannot be reset", detail=label)
        if existing is None:
            conn.execute(
                f"INSERT INTO {kind.programmes} (horse_id, {kind.label},"
                " interval_days, last_on, next_due_on, status, created_at,"
                " created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
                (horse, label, interval, last, due, at, who, at, who),
            )
        else:
            conn.execute(
                f"UPDATE {kind.programmes} SET interval_days = ?, last_on = ?,"
                " next_due_on = ?, updated_at = ?, updated_by = ? WHERE id = ?",
                (interval, last, due, at, who, existing["id"]),
            )
        row = _find(conn, kind, horse, label)
        if row is None:  # written above in this transaction
            raise ConflictError("programme vanished during set", detail=label)
        audit(
            conn,
            who,
            f"{kind.stem}.programme.set",
            f"{kind.stem}_programme",
            str(row["id"]),
            {
                "horse_id": horse,
                kind.label: label,
                "interval_days": interval,
                "next_due_on": due,
                "created": existing is None,
            },
            at,
        )
    result = programme_view(kind, row)
    result["created"] = existing is None
    return result


def record_dose(
    store: Store,
    kind: ProgrammeKind,
    *,
    actor: str,
    horse_id: int,
    label_value: str,
    given_on: str,
    extra: dict[str, object],
) -> dict[str, object]:
    """Record a dose and advance next due from ``given_on`` (no drift)."""
    who = require_actor(actor)
    horse = _horse_id(horse_id)
    label = require_text(label_value, kind.label, max_length=120)
    given = yard_date(given_on, "given_on")
    at = utc_now_iso()
    with store.transaction() as conn:
        programme = _find(conn, kind, horse, label)
        if programme is None:
            raise NotFoundError(
                f"no {kind.stem} programme for this horse and {kind.label}", detail=label
            )
        if programme["status"] != "active":
            raise ConflictError("programme is archived", detail=label)
        last_on = programme["last_on"]
        if isinstance(last_on, str) and given.isoformat() < last_on:
            raise ConflictError("given_on is before the last dose", detail=last_on)
        columns = ", ".join(extra)
        marks = ", ".join("?" for _ in extra)
        cur = conn.execute(
            f"INSERT INTO {kind.records} (programme_id, horse_id, {kind.label},"
            f" given_on, {columns}, created_at, created_by, updated_at, updated_by)"
            f" VALUES (?, ?, ?, ?, {marks}, ?, ?, ?, ?)",
            (programme["id"], horse, label, given.isoformat(), *extra.values(), at, who, at, who),
        )
        due = add_days(given, int(str(programme["interval_days"])))
        conn.execute(
            f"UPDATE {kind.programmes} SET last_on = ?, next_due_on = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (given.isoformat(), due, at, who, programme["id"]),
        )
        audit(
            conn,
            who,
            f"{kind.stem}.record",
            f"{kind.stem}_record",
            str(cur.lastrowid),
            {
                "horse_id": horse,
                kind.label: label,
                "given_on": given.isoformat(),
                "next_due_on": due,
                **extra,
            },
            at,
        )
        record = dict(
            conn.execute(f"SELECT * FROM {kind.records} WHERE id = ?", (cur.lastrowid,)).fetchone()
        )
        updated = _find(conn, kind, horse, label)
        if updated is None:  # updated above in this transaction
            raise ConflictError("programme vanished during record", detail=label)
    return {"record": record, "programme": programme_view(kind, updated)}


def list_programmes(
    store: Store,
    kind: ProgrammeKind,
    *,
    page: Page,
    sort: str = "next_due_on",
    horse_id: int | None = None,
    status: str | None = None,
) -> dict[str, object]:
    filters: list[tuple[str, object]] = []
    if horse_id is not None:
        filters.append(("horse_id", _horse_id(horse_id)))
    if status is not None:
        filters.append(("status", require_choice(status, "status", PROGRAMME_STATUSES)))
    columns = {
        "next_due_on": "next_due_on",
        "horse_id": "horse_id",
        "status": "status",
        "id": "id",
        kind.label: kind.label,
    }
    return paged(
        store,
        table=kind.programmes,
        filters=filters,
        sort=sort,
        columns=columns,
        page=page,
        view=lambda row: programme_view(kind, row),
    )


def archive_programme(
    store: Store, kind: ProgrammeKind, *, actor: str, horse_id: int, label_value: str
) -> dict[str, object]:
    who, at = require_actor(actor), utc_now_iso()
    horse = _horse_id(horse_id)
    label = require_text(label_value, kind.label, max_length=120)
    with store.transaction() as conn:
        row = _find(conn, kind, horse, label)
        if row is None:
            raise NotFoundError(f"no {kind.stem} programme", detail=label)
        if row["status"] != "active":
            raise ConflictError("programme already archived", detail=label)
        conn.execute(
            f"UPDATE {kind.programmes} SET status = 'archived',"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (at, who, row["id"]),
        )
        audit(
            conn,
            who,
            f"{kind.stem}.programme.archive",
            f"{kind.stem}_programme",
            str(row["id"]),
            {"horse_id": horse, kind.label: label},
            at,
        )
        updated = _find(conn, kind, horse, label)
        if updated is None:
            raise ConflictError("programme vanished during archive", detail=label)
    return programme_view(kind, updated)


def due_programmes(
    store: Store,
    kind: ProgrammeKind,
    *,
    today: str,
    window: int,
    horse_id: int | None = None,
) -> list[dict[str, object]]:
    """Active programmes due by ``today + window`` (inclusive)."""
    day = yard_date(today, "today")
    horizon = (day + timedelta(days=window_days(window))).isoformat()
    sql = f"SELECT * FROM {kind.programmes} WHERE status = 'active' AND next_due_on <= ?"
    params: tuple[object, ...] = (horizon,)
    if horse_id is not None:
        sql += " AND horse_id = ?"
        params += (_horse_id(horse_id),)
    rows = store.query(sql + " ORDER BY next_due_on, horse_id, id", params)
    items: list[dict[str, object]] = []
    for row in rows:
        due = yard_date(str(row["next_due_on"]), "next_due_on")
        view = programme_view(kind, row)
        view["programme_kind"] = kind.stem
        view["days_until_due"] = (due - day).days
        view["overdue"] = due < day
        items.append(view)
    return items


def list_records(
    store: Store,
    kind: ProgrammeKind,
    *,
    page: Page,
    sort: str = "-given_on",
    horse_id: int | None = None,
) -> dict[str, object]:
    filters: list[tuple[str, object]] = []
    if horse_id is not None:
        filters.append(("horse_id", _horse_id(horse_id)))
    columns = {"given_on": "given_on", "horse_id": "horse_id", "id": "id"}
    return paged(
        store,
        table=kind.records,
        filters=filters,
        sort=sort,
        columns=columns,
        page=page,
        view=lambda row: dict(row),
    )
