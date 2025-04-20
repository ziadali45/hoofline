"""Shared helpers for competitions & entries (migrations 65-69).

Money is integer USD cents, scores are integer hundredths, and
refunds are integer basis points rounded half-up. Every mutation
runs in a ``BEGIN IMMEDIATE`` transaction with its audit entry in
the same commit. An entry's fee is a snapshot of the class fee at
entry time: later class price changes never rewrite entered fees.
See ``docs/competitions.md``.
"""

from __future__ import annotations

import re
import sqlite3

from hoofline.errors import ValidationError
from hoofline.health_common import meta_view, paged, row_by_ref, total
from hoofline.records import utc_now_iso
from hoofline.stock import _check_transition
from hoofline.store import audit_entry
from hoofline.validation import parse_iso_date, require_text, round_half_up_div

__all__ = ["meta_view", "paged", "row_by_ref", "total"]

# Generic transition guard and paging already exist; reuse, never copy.
check_transition = _check_transition

COMPETITION_STATUSES = ("draft", "open", "closed", "running", "finished", "cancelled")
ENTRY_STATUSES = ("entered", "withdrawn", "started", "placed", "eliminated", "retired")
FEE_STATUSES = ("pending", "invoiced", "partially_refunded", "refunded", "void")
RESULT_OUTCOMES = ("placed", "eliminated", "retired")

# Explicit state machines: any pair not listed is a ConflictError.
COMPETITION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("open", "cancelled"),
    "open": ("closed", "cancelled"),
    "closed": ("running",),
    "running": ("finished",),
    "finished": (),
    "cancelled": (),
}
ENTRY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "entered": ("withdrawn", "started"),
    "started": ("placed", "eliminated", "retired"),
    "withdrawn": (),
    "placed": (),
    "eliminated": (),
    "retired": (),
}

MAX_ENTRIES_LIMIT = 1000
_CODE = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,30}$")


def refund_bp_for(*, today: str, entries_close_on: str, starts_on: str) -> int:
    """Withdrawal tier: 100% through close date, 50% after close
    but before the start date, 0% from the start date onward."""
    day = parse_iso_date(today, "today")
    if day <= entries_close_on:
        return 10000
    return 5000 if day < starts_on else 0


def refund_cents_for(fee_cents: int, refund_bp: int) -> int:
    """Half-up bp share of a fee snapshot, in USD cents."""
    return round_half_up_div(fee_cents * refund_bp, 10000)


def class_code(value: str) -> str:
    """Class codes normalize to upper case; shape is validated."""
    cleaned = require_text(value, "class code", max_length=31).upper()
    if not _CODE.match(cleaned):
        raise ValidationError("class code must be letters, digits, and dashes", detail=cleaned)
    return cleaned


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_id: str,
    detail: dict[str, object],
    stamp: str | None = None,
) -> None:
    audit_entry(conn, actor, action, "competition", entity_id, detail, stamp or utc_now_iso())


def competition_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "name": str(row["name"]),
        "venue": str(row["venue"]),
        "starts_on": str(row["starts_on"]),
        "ends_on": str(row["ends_on"]),
        "entries_close_on": str(row["entries_close_on"]),
        "status": str(row["status"]),
        "notes": row["notes"],
        **meta_view(row),
    }


def class_view(row: dict[str, object]) -> dict[str, object]:
    view: dict[str, object] = {
        "id": int(str(row["id"])),
        "competition_id": int(str(row["competition_id"])),
        "code": str(row["code"]),
        "name": str(row["name"]),
        "entry_fee_cents": int(str(row["entry_fee_cents"])),
        "max_entries": int(str(row["max_entries"])),
        **meta_view(row),
    }
    if "competition_ref" in row:
        view["competition_ref"] = str(row["competition_ref"])
    if "entries_live" in row:
        view["entries_live"] = int(str(row["entries_live"]))
        view["places_left"] = int(str(row["max_entries"])) - int(str(row["entries_live"]))
    return view


def _opt_int(row: dict[str, object], key: str) -> int | None:
    return None if row[key] is None else int(str(row[key]))


def entry_view(row: dict[str, object]) -> dict[str, object]:
    view: dict[str, object] = {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "class_id": int(str(row["class_id"])),
        "horse_id": int(str(row["horse_id"])),
        "rider_name": str(row["rider_name"]),
        "owner_id": int(str(row["owner_id"])),
        "status": str(row["status"]),
        "fee_cents": int(str(row["fee_cents"])),
        "entered_on": str(row["entered_on"]),
        "withdrawn_on": row["withdrawn_on"],
        "refund_bp": _opt_int(row, "refund_bp"),
        "refund_cents": _opt_int(row, "refund_cents"),
        "withdraw_reason": row["withdraw_reason"],
        **meta_view(row),
    }
    for key in ("competition_ref", "class_code", "horse_ref", "owner_ref"):
        if key in row:
            view[key] = str(row[key])
    return view


def result_view(row: dict[str, object]) -> dict[str, object]:
    view: dict[str, object] = {
        "id": int(str(row["id"])),
        "entry_id": int(str(row["entry_id"])),
        "class_id": int(str(row["class_id"])),
        "placing": _opt_int(row, "placing"),
        "score_x100": _opt_int(row, "score_x100"),
        "prize_cents": int(str(row["prize_cents"])),
        "tied": bool(int(str(row["tied"]))),
        "notes": row["notes"],
        **meta_view(row),
    }
    for key in ("entry_ref", "class_code", "horse_ref", "rider_name", "entry_status"):
        if key in row:
            view[key] = str(row[key])
    return view


def fee_view(row: dict[str, object]) -> dict[str, object]:
    amount = int(str(row["amount_cents"]))
    refund = int(str(row["refund_cents"]))
    return {
        "id": int(str(row["id"])),
        "entry_id": int(str(row["entry_id"])),
        "owner_id": int(str(row["owner_id"])),
        "amount_cents": amount,
        "refund_bp": int(str(row["refund_bp"])),
        "refund_cents": refund,
        "net_cents": amount - refund,
        "status": str(row["status"]),
        "invoice_id": _opt_int(row, "invoice_id"),
        **meta_view(row),
    }


_TABLES = {
    "competition": "competitions",
    "entry": "competition_entries",
    "horse": "horses",
    "owner": "owners",
    "invoice": "invoices",
}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    """One ref lookup for every entity; NotFound names the entity."""
    return row_by_ref(conn, _TABLES[entity], ref, entity)


def validate_dates(starts_on: str, ends_on: str, entries_close_on: str) -> tuple[str, str, str]:
    """Yard dates with close <= start <= end, all explicit."""
    starts = parse_iso_date(starts_on, "starts_on")
    ends = parse_iso_date(ends_on, "ends_on")
    close = parse_iso_date(entries_close_on, "entries_close_on")
    if ends < starts:
        raise ValidationError("ends_on is before starts_on", detail=f"{starts}..{ends}")
    if close > starts:
        raise ValidationError("entries_close_on is after starts_on", detail=f"{close} > {starts}")
    return starts, ends, close


def competition_class_filters(
    competition_ref: str | None, class_code_value: str | None
) -> tuple[list[str], tuple[object, ...]]:
    """Shared competition/class list filters (aliases comp/c)."""
    clauses: list[str] = []
    params: tuple[object, ...] = ()
    if competition_ref is not None:
        clauses.append("comp.ref = ?")
        params += (require_text(competition_ref, "competition ref", max_length=20),)
    if class_code_value is not None:
        clauses.append("c.code = ?")
        params += (class_code(class_code_value),)
    return clauses, params
