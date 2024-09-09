"""Dated contract changes and proration (migration 27).

Package, price, notice period, and fixed end never edit history:
each change is a row effective on a date. A change effective today
or earlier applies immediately; a future change stays ``pending``
until :func:`apply_due_changes` runs. A newer change to the same
field supersedes a pending one, which stays readable as history.
"""

from __future__ import annotations

import sqlite3
from datetime import date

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
        days = require_int(_as_int(value, field), field, minimum=0,
                           maximum=cc.MAX_NOTICE_DAYS)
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


def _apply(conn: sqlite3.Connection, contract_id: int, field: str,
           value: str | None, who: str, stamp: str) -> None:
    """Write one validated field onto the contract row (allow-list)."""
    if field not in FIELDS:
        raise ConflictError("unknown contract field", detail=field)
    stored: object = int(value) if field in ("monthly_cents", "notice_days") and value else value
    conn.execute(
        f"UPDATE contracts SET {field} = ?, updated_at = ?, updated_by = ? WHERE id = ?",
        (stored, stamp, who, contract_id),
    )
