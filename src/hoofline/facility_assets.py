"""Facility assets: create, show, list, condition and status moves.

An ``unsafe`` asset is always ``out_of_service`` with a note
saying why; the pair moves together here and in the DDL check.
``retired`` is terminal and nothing is hard-deleted. A periodic
inspection interval is optional: null means no scheduled cycle.
See ``docs/facilities.md``.
"""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.facility_common import (
    ASSET_CONDITIONS, ASSET_KINDS, ASSET_STATUSES, ASSET_TRANSITIONS,
    audit, check_transition, fetch_ref, meta,
)
from hoofline.records import Page, choice_filters, new_reference, page_of, paged, total
from hoofline.records import utc_now_iso, where_of
from hoofline.store import Store
from hoofline.validation import (
    optional_text, parse_iso_date, require_actor, require_choice, require_int,
    require_money_cents, require_text,
)


def asset_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]), "kind": str(row["kind"]),
        "name": str(row["name"]), "location": str(row["location"]),
        "condition": str(row["condition"]), "status": str(row["status"]),
        "installed_on": str(row["installed_on"]),
        "purchase_cents": int(str(row["purchase_cents"])),
        "replacement_cents": int(str(row["replacement_cents"])),
        "inspection_interval_days": row["inspection_interval_days"],
        "status_note": row["status_note"], **meta(row),
    }
