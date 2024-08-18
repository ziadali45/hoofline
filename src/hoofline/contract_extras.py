"""Included contract services / extras (migration 26).

Each extra is a coded monthly line (``qty * unit_cents``) effective
from a date; removal stamps ``effective_to`` and keeps the row, so
past invoices can always be explained. One active row per code per
contract. Extras may be added to draft/active/suspended/notice
contracts, never to terminal ones.
"""

from __future__ import annotations

import re
import sqlite3

from hoofline import contract_common as cc
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    MAX_NAME,
    parse_iso_date,
    require_actor,
    require_int,
    require_money_cents,
    require_text,
)

_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,31}$")
MAX_QTY = 1000


def _clean_code(code: str) -> str:
    cleaned = require_text(code, "code", max_length=32).upper()
    if not _CODE.match(cleaned):
        raise ValidationError("code must be A-Z, 0-9, underscore", detail=cleaned)
    return cleaned


def _service_view(row: dict[str, object], contract_ref: str) -> dict[str, object]:
    qty, unit = int(str(row["qty"])), int(str(row["unit_cents"]))
    return {
        "id": int(str(row["id"])),
        "contract_ref": contract_ref,
        "code": str(row["code"]),
        "description": str(row["description"]),
        "qty": qty,
        "unit_cents": unit,
        "monthly_cents": qty * unit,
        "effective_from": str(row["effective_from"]),
        "effective_to": row["effective_to"],
        "status": str(row["status"]),
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
    }
