"""Prepaid lesson packages (migration 49): credits per owner/type.

A credit is reserved at booking and refunded only under the
cancellation rule in :mod:`hoofline.lessons`; expired credits
(``expires_on`` before the lesson date) are unusable, loudly.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from hoofline.errors import ConflictError, NotFoundError
from hoofline.lesson_common import (
    MAX_CREDITS,
    audit,
    fetch_ref,
    fetch_type,
    meta,
    paged,
    total,
    usable_owner,
)
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_int,
    require_money_cents,
    require_text,
)

_SELECT = (
    "SELECT p.*, o.ref AS owner_ref, t.code AS type_code FROM lesson_packages p"
    " JOIN owners o ON o.id = p.owner_id JOIN lesson_types t ON t.id = p.type_id"
)


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def package_view(row: dict[str, object], *, today: str | None = None) -> dict[str, object]:
    used, credits = int(str(row["credits_used"])), int(str(row["credits_total"]))
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "owner_ref": str(row["owner_ref"]),
        "type_code": str(row["type_code"]),
        "credits_total": credits,
        "credits_used": used,
        "credits_remaining": credits - used,
        "expires_on": str(row["expires_on"]),
        "expired": str(row["expires_on"]) < (today or _today()),
        "price_cents": int(str(row["price_cents"])),
        **meta(row),
    }
