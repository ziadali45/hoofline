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


def add_asset(store: Store, *, actor: str, kind: str, name: str, location: str,
              condition: str, installed_on: str, purchase_cents: int,
              replacement_cents: int, inspection_interval_days: int | None,
              status_note: str | None = None) -> dict[str, object]:
    """Create an active asset, or out_of_service when unsafe."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", ASSET_KINDS)
    clean_name = require_text(name, "name", max_length=120)
    clean_location = require_text(location, "location", max_length=120)
    clean_condition = require_choice(condition, "condition", ASSET_CONDITIONS)
    installed = parse_iso_date(installed_on, "installed_on")
    purchase = require_money_cents(purchase_cents, "purchase_cents")
    replacement = require_money_cents(replacement_cents, "replacement_cents")
    interval = None if inspection_interval_days is None else require_int(
        inspection_interval_days, "inspection_interval_days", minimum=1, maximum=3650)
    note = optional_text(status_note, "status_note", max_length=500)
    if clean_condition == "unsafe" and note is None:
        raise ConflictError("unsafe asset requires a status note")
    if clean_condition != "unsafe" and note is not None:
        raise ConflictError("status note is only for an unsafe asset")
    status = "out_of_service" if clean_condition == "unsafe" else "active"
    stamp, ref = utc_now_iso(), new_reference("AST")
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO facility_assets (ref, kind, name, location, condition, status,"
            " installed_on, purchase_cents, replacement_cents, inspection_interval_days,"
            " status_note, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ref, clean_kind, clean_name, clean_location, clean_condition, status,
             installed, purchase, replacement, interval, note, stamp, who, stamp, who))
        audit(conn, who, "facility.asset.add", ref,
              {"kind": clean_kind, "condition": clean_condition, "status": status,
               "purchase_cents": purchase, "replacement_cents": replacement}, stamp)
        return asset_view(fetch_ref(conn, "facility asset", ref))
