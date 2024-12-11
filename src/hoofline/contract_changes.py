"""Dated contract changes and proration (migration 27).

Package, price, notice period, and fixed end never edit history:
each change is a row effective on a date. A change effective today
or earlier applies immediately; a future change stays ``pending``
until :func:`apply_due_changes` runs. A newer change to the same
field supersedes a pending one, which stays readable as history.
"""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date, timedelta

from hoofline import contract_common as cc
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, utc_now_iso
from hoofline.stock import round_half_up_div
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)

FIELDS = ("package", "monthly_cents", "notice_days", "ends_on")


def prorate_monthly(monthly_cents: int, days_used: int, days_in_month: int) -> int:
    """Half-up proration: ``monthly * days_used / days_in_month``."""
    monthly = require_money_cents(monthly_cents, "monthly_cents")
    used = require_int(days_used, "days_used", minimum=0, maximum=31)
    dim = require_int(days_in_month, "days_in_month", minimum=28, maximum=31)
    if used > dim:
        raise ValidationError("days_used exceeds days_in_month", detail=f"{used}>{dim}")
    return round_half_up_div(monthly * used, dim)


def _as_int(value: str | None, field: str) -> int:
    text = require_text(value or "", field, max_length=20)
    try:
        return int(text)
    except ValueError:
        raise ValidationError(f"{field} must be an integer", detail=text) from None


def _validate_value(field: str, value: str | None) -> str | None:
    """Normalize a change value to its stored text form."""
    if field == "package":
        return require_choice(value or "", "package", cc.PACKAGES)
    if field == "monthly_cents":
        cents = require_money_cents(_as_int(value, field), field)
        if cents == 0 or cents > cc.MAX_MONTHLY_CENTS:
            raise ValidationError("monthly_cents must be positive", detail=str(cents))
        return str(cents)
    if field == "notice_days":
        days = require_int(_as_int(value, field), field, minimum=0, maximum=cc.MAX_NOTICE_DAYS)
        return str(days)
    return parse_iso_date(value, "ends_on") if value is not None else None


def _current_text(contract: dict[str, object], field: str) -> str | None:
    value = contract[field]
    return None if value is None else str(value)


def _change_view(row: dict[str, object], contract_ref: str) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "contract_ref": contract_ref,
        "effective_on": str(row["effective_on"]),
        "field": str(row["field"]),
        "old_value": row["old_value"],
        "new_value": row["new_value"],
        "reason": str(row["reason"]),
        "status": str(row["status"]),
        "applied_at": row["applied_at"],
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
    }


def _apply(
    conn: sqlite3.Connection, contract_id: int, field: str, value: str | None, who: str, stamp: str
) -> None:
    """Write one validated field onto the contract row (allow-list)."""
    if field not in FIELDS:
        raise ConflictError("unknown contract field", detail=field)
    stored: object = int(value) if field in ("monthly_cents", "notice_days") and value else value
    conn.execute(
        f"UPDATE contracts SET {field} = ?, updated_at = ?, updated_by = ? WHERE id = ?",
        (stored, stamp, who, contract_id),
    )


def change_contract(
    store: Store,
    *,
    actor: str,
    ref: str,
    field: str,
    value: str | None,
    effective_on: str,
    reason: str,
    today: date | None = None,
) -> dict[str, object]:
    """Record a dated change; apply now if effective, else pend it."""
    who = require_actor(actor)
    clean_field = require_choice(field, "field", FIELDS)
    new_value = _validate_value(clean_field, value)
    effective = parse_iso_date(effective_on, "effective_on")
    clean_reason = require_text(reason, "reason")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        contract = cc.mutable_contract(conn, ref)
        old_value = _current_text(contract, clean_field)
        if new_value == old_value:
            raise ValidationError(f"{clean_field} is already {new_value!r}", detail=ref)
        if effective < str(contract["starts_on"]):
            raise ValidationError("effective_on before starts_on", detail=effective)
        if (
            clean_field == "ends_on"
            and new_value is not None
            and new_value <= str(contract["starts_on"])
        ):
            raise ValidationError("ends_on must be after starts_on", detail=new_value)
        conn.execute(
            "UPDATE contract_changes SET status = 'superseded', updated_at = ?,"
            " updated_by = ? WHERE contract_id = ? AND field = ? AND status = 'pending'",
            (stamp, who, contract["id"], clean_field),
        )
        due = effective <= cc.resolve_today(today).isoformat()
        cursor = conn.execute(
            "INSERT INTO contract_changes (contract_id, effective_on, field, old_value,"
            " new_value, reason, status, applied_at, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                contract["id"],
                effective,
                clean_field,
                old_value,
                new_value,
                clean_reason,
                "applied" if due else "pending",
                stamp if due else None,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        if due:
            _apply(conn, int(str(contract["id"])), clean_field, new_value, who, stamp)
        row = conn.execute(
            "SELECT * FROM contract_changes WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        view = _change_view(dict(row), ref)
        cc.audit_contract(conn, who, "contract.change", contract, view, stamp)
    return view


def apply_due_changes(
    store: Store, *, actor: str, as_of: str | None = None, today: date | None = None
) -> dict[str, object]:
    """Apply every pending change effective on or before ``as_of``.

    Idempotent: applied rows leave the pending set, so a second run
    applies zero. Terminal contracts keep their pending rows pending
    and are reported, never silently skipped.
    """
    who = require_actor(actor)
    cutoff = parse_iso_date(as_of, "as_of") if as_of else cc.resolve_today(today).isoformat()
    stamp = utc_now_iso()
    applied: list[dict[str, object]] = []
    blocked: list[str] = []
    with store.transaction() as conn:
        rows = conn.execute(
            "SELECT ch.*, c.ref AS contract_ref, c.status AS contract_status"
            " FROM contract_changes ch JOIN contracts c ON c.id = ch.contract_id"
            " WHERE ch.status = 'pending' AND ch.effective_on <= ?"
            " ORDER BY ch.effective_on, ch.id",
            (cutoff,),
        ).fetchall()
        for raw in rows:
            row = dict(raw)
            if str(row["contract_status"]) in cc.TERMINAL_STATUSES:
                blocked.append(str(row["contract_ref"]))
                continue
            _apply(
                conn,
                int(str(row["contract_id"])),
                str(row["field"]),
                row["new_value"] if row["new_value"] is None else str(row["new_value"]),
                who,
                stamp,
            )
            conn.execute(
                "UPDATE contract_changes SET status = 'applied', applied_at = ?,"
                " updated_at = ?, updated_by = ? WHERE id = ?",
                (stamp, stamp, who, row["id"]),
            )
            row["status"], row["applied_at"] = "applied", stamp
            view = _change_view(row, str(row["contract_ref"]))
            applied.append(view)
            cc.audit_contract(
                conn, who, "contract.change.apply", {"ref": row["contract_ref"]}, view, stamp
            )
    return {
        "as_of": cutoff,
        "applied_count": len(applied),
        "applied": applied,
        "blocked_terminal": blocked,
    }


def list_changes(
    store: Store,
    *,
    ref: str,
    page: Page,
    sort: str = "effective_on",
    status: str | None = None,
) -> dict[str, object]:
    """Bounded change history for one contract, oldest first."""
    contract = cc.fetch_contract(store.conn, ref)
    result = cc.list_child(
        store,
        "contract_changes",
        int(str(contract["id"])),
        page=page,
        sort=sort,
        status=status,
    )
    items = result["items"]
    assert isinstance(items, list)
    result["items"] = [_change_view(item, ref) for item in items]
    return result


def _monthly_timeline(store: Store, contract: dict[str, object]) -> list[tuple[str, int]]:
    """(effective_on, monthly_cents) points, earliest first.

    The base rate is the first change's old value when changes
    exist, else the contract's current rate; superseded rows are
    history only and never price a period.
    """
    rows = store.query(
        "SELECT effective_on, old_value, new_value FROM contract_changes"
        " WHERE contract_id = ? AND field = 'monthly_cents' AND status != 'superseded'"
        " ORDER BY effective_on, id",
        (contract["id"],),
    )
    if not rows:
        return [(str(contract["starts_on"]), int(str(contract["monthly_cents"])))]
    points = [(str(contract["starts_on"]), int(str(rows[0]["old_value"])))]
    points += [(str(row["effective_on"]), int(str(row["new_value"]))) for row in rows]
    return points


def _rate_on(points: list[tuple[str, int]], day: date) -> int:
    rate = points[0][1]
    for effective, cents in points:
        if date.fromisoformat(effective) <= day:
            rate = cents
    return rate


def charge_for_period(
    store: Store, *, ref: str, period_start: str, period_end: str
) -> dict[str, object]:
    """Prorated base charge for ``[period_start, period_end)``.

    Segments split at calendar-month and rate-change boundaries;
    each segment is half-up prorated by its own month length, so a
    mid-month package/price change prices both sides exactly.
    Suspended and terminal contracts are not billable and conflict.
    """
    start = date.fromisoformat(parse_iso_date(period_start, "period_start"))
    end = date.fromisoformat(parse_iso_date(period_end, "period_end"))
    if end <= start:
        raise ValidationError("period_end must be after period_start", detail=period_end)
    contract = cc.fetch_contract(store.conn, ref)
    if str(contract["status"]) not in cc.BILLABLE_STATUSES:
        raise ConflictError(f"a {contract['status']} contract is not billable", detail=ref)
    if start < date.fromisoformat(str(contract["starts_on"])):
        raise ValidationError("period starts before the contract", detail=period_start)
    points = _monthly_timeline(store, contract)
    segments: list[dict[str, object]] = []
    cursor = start
    while cursor < end:
        month_end = date(
            cursor.year, cursor.month, calendar.monthrange(cursor.year, cursor.month)[1]
        )
        seg_end = min(end, month_end + timedelta(days=1))
        for effective, _cents in points:
            boundary = date.fromisoformat(effective)
            if cursor < boundary < seg_end:
                seg_end = boundary
        days = (seg_end - cursor).days
        dim = calendar.monthrange(cursor.year, cursor.month)[1]
        rate = _rate_on(points, cursor)
        segments.append(
            {
                "from": cursor.isoformat(),
                "to": seg_end.isoformat(),
                "days": days,
                "days_in_month": dim,
                "monthly_cents": rate,
                "amount_cents": prorate_monthly(rate, days, dim),
            }
        )
        cursor = seg_end
    return {
        "contract_ref": ref,
        "period_start": period_start,
        "period_end": period_end,
        "segments": segments,
        "total_cents": sum(int(str(seg["amount_cents"])) for seg in segments),
    }
