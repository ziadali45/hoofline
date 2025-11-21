"""Shared helpers for reports & analytics (migrations 90-94); see docs/reports.md."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date

from hoofline.errors import NotFoundError, ValidationError
from hoofline.records import meta_view
from hoofline.store import domain_audit
from hoofline.validation import (
    parse_iso_date,
    require_choice,
    require_int,
    require_text,
    round_half_up_div,
)

KINDS = ("occupancy", "revenue", "ageing", "lessons", "feed_cost", "health", "staff", "summary")
STATUSES, RUN_STATUSES = ("active", "archived"), ("completed", "failed")
BUCKETS = ("not_due", "days_0_30", "days_31_60", "days_61_90", "days_90_plus")
MAX_PERIOD_DAYS, _CODE = 366 * 5, re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,40}$")
audit = domain_audit("report")


def report_code(value: str) -> str:
    """Normalize a definition code: upper case, letters/digits/-/_. """
    cleaned = require_text(value, "code", max_length=41).upper()
    if not _CODE.match(cleaned):
        raise ValidationError("code must be letters, digits, dashes, underscores",
                              detail=cleaned)
    return cleaned


def kind_of(value: str) -> str:
    return require_choice(value, "kind", KINDS)


def period(start: str, end: str) -> tuple[date, date]:
    """Half-open ``[start, end)`` yard dates, bounded and ordered."""
    first = date.fromisoformat(parse_iso_date(start, "period_start"))
    last = date.fromisoformat(parse_iso_date(end, "period_end"))
    if last <= first:
        raise ValidationError("period_end must be after period_start",
                              detail=f"{start}..{end}")
    if (last - first).days > MAX_PERIOD_DAYS:
        raise ValidationError("period is too long", detail=f"max {MAX_PERIOD_DAYS} days")
    return first, last


def bp(numerator: int, denominator: int) -> int | None:
    """Basis points half-up; ``None`` when the denominator is zero."""
    require_int(numerator, "numerator")
    require_int(denominator, "denominator", minimum=0)
    return None if denominator == 0 else round_half_up_div(numerator * 10000, denominator)


GROUPINGS = ("none", "barn", "kind", "code", "month", "package", "bucket",
             "instructor", "type", "item", "staff", "owner")


def clean_params(params: dict[str, object] | None) -> dict[str, object]:
    """Validate saved params loudly; unknown keys are never ignored."""
    if params is None:
        return {}
    if not isinstance(params, dict):
        raise ValidationError("params must be an object", detail=type(params).__name__)
    unknown = sorted(set(params) - {"group_by", "limit_rows"})
    if unknown:
        raise ValidationError("unknown report params", detail=", ".join(unknown))
    cleaned: dict[str, object] = {}
    if "group_by" in params:
        cleaned["group_by"] = require_choice(str(params["group_by"]), "group_by", GROUPINGS)
    if "limit_rows" in params:
        limit = params["limit_rows"]
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise ValidationError("limit_rows must be an integer", detail=repr(limit))
        cleaned["limit_rows"] = require_int(limit, "limit_rows", minimum=1, maximum=500)
    return cleaned


def params_json(params: dict[str, object] | None) -> str:
    return json.dumps(clean_params(params), sort_keys=True)


def fetch_definition(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    cleaned = report_code(code)
    row = conn.execute("SELECT * FROM report_definitions WHERE code = ?",
                       (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("report definition not found", detail=cleaned)
    return dict(row)


def definition_view(row: dict[str, object]) -> dict[str, object]:
    return {"id": int(str(row["id"])), "ref": str(row["ref"]), "code": str(row["code"]),
            "name": str(row["name"]), "kind": str(row["kind"]),
            "description": row["description"],
            "params": json.loads(str(row["params_json"])),
            "status": str(row["status"]), **meta_view(row)}


def group_by(params: dict[str, object] | None, allowed: tuple[str, ...]) -> str:
    """The validated grouping for one kind; ``none`` when unspecified."""
    cleaned = clean_params(params)
    grouping = str(cleaned.get("group_by", "none"))
    if grouping not in allowed:
        raise ValidationError("group_by not supported for this report kind",
                              detail=f"{grouping}; allowed: {', '.join(allowed)}")
    return grouping


def row(group_key: str, label: str, *, count: int = 0, amount_cents: int = 0,
        numerator: int | None = None, denominator: int | None = None,
        detail: dict[str, object] | None = None) -> dict[str, object]:
    """One grouped breakdown row, persisted verbatim into run rows."""
    value_bp = bp(numerator, denominator) if numerator is not None \
        and denominator is not None else None
    return {"group_key": group_key, "label": label, "count": count,
            "amount_cents": amount_cents, "numerator": numerator,
            "denominator": denominator, "value_bp": value_bp,
            "detail": detail or {}}


def kpi(metric: str, numerator: int, denominator: int, *, unit: str = "bp",
        value_cents: int | None = None) -> dict[str, object]:
    """One KPI: numerator and denominator always beside the value."""
    return {"metric": require_text(metric, "metric", max_length=80),
            "numerator": numerator, "denominator": denominator,
            "value_bp": bp(numerator, denominator) if unit == "bp" else None,
            "value_cents": value_cents, "unit": unit}
