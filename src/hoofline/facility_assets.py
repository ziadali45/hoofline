"""Facility assets: create, show, list, condition and status moves.

An ``unsafe`` asset is always ``out_of_service`` with a note
saying why; the pair moves together here and in the DDL check.
``retired`` is terminal and nothing is hard-deleted. A periodic
inspection interval is optional: null means no scheduled cycle.
See ``docs/facilities.md``.
"""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.facility_common import ASSET_TRANSITIONS, audit, check_transition, fetch_ref, meta
from hoofline.records import (
    Page,
    choice_filters,
    new_reference,
    page_of,
    paged,
    total,
    utc_now_iso,
    where_of,
)
from hoofline.schema.facility_migrations import ASSET_CONDITIONS, ASSET_KINDS, ASSET_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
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


def get_asset(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return asset_view(fetch_ref(conn, "facility asset", ref))


_SORTS = {"ref": "a.ref", "name": "a.name", "kind": "a.kind", "status": "a.status",
          "condition": "a.condition", "location": "a.location",
          "installed_on": "a.installed_on", "replacement_cents": "a.replacement_cents"}


def list_assets(store: Store, *, page: Page, sort: str = "name",
                status: str | None = None, kind: str | None = None,
                condition: str | None = None,
                location: str | None = None) -> dict[str, object]:
    """Paged assets; exact filters, allow-list sort, bound params."""
    clauses, params = choice_filters(
        (("a.status", status, ASSET_STATUSES), ("a.kind", kind, ASSET_KINDS),
         ("a.condition", condition, ASSET_CONDITIONS)))
    if location is not None:
        clauses.append("a.location = ?")
        params.append(require_text(location, "location", max_length=120))
    from_where = f"facility_assets a{where_of(clauses)}"
    rows = paged(store, select="SELECT a.*", from_where=from_where, params=tuple(params),
                 order="a.id", page=page, sort=sort, sorts=_SORTS)
    count = total(store, from_where, tuple(params))
    return page_of([asset_view(row) for row in rows], count, page)


def set_asset_status(store: Store, *, actor: str, ref: str, status: str,
                     note: str | None = None) -> dict[str, object]:
    """Move active/maintenance/out_of_service/retired with guards.

    ``out_of_service`` requires a note, other moves must not carry
    one, an unsafe asset cannot return to service by status alone,
    and retiring is refused while live work or a scheduled
    inspection still points at the asset.
    """
    who = require_actor(actor)
    target = require_choice(status, "status", ASSET_STATUSES)
    clean_note = optional_text(note, "note", max_length=500)
    if target == "out_of_service" and clean_note is None:
        raise ConflictError("out_of_service asset requires a note", detail=ref)
    if target != "out_of_service" and clean_note is not None:
        raise ConflictError("note is only for out_of_service", detail=ref)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "facility asset", ref)
        check_transition(ASSET_TRANSITIONS, "facility asset", str(row["status"]), target)
        if row["condition"] == "unsafe" and target in ("active", "maintenance"):
            raise ConflictError("regrade the unsafe condition first", detail=ref)
        if target == "retired":
            live = conn.execute(
                "SELECT COUNT(*) FROM facility_work_orders WHERE asset_id = ?"
                " AND status IN ('open', 'scheduled', 'in_progress', 'on_hold')",
                (row["id"],)).fetchone()[0]
            pending = conn.execute(
                "SELECT COUNT(*) FROM facility_inspections WHERE asset_id = ?"
                " AND status = 'scheduled'", (row["id"],)).fetchone()[0]
            if live or pending:
                raise ConflictError(
                    "asset has live work or a scheduled inspection", detail=ref)
        conn.execute(
            "UPDATE facility_assets SET status = ?, status_note = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (target, clean_note, stamp, who, row["id"]))
        audit(conn, who, "facility.asset.status", str(row["ref"]),
              {"from": row["status"], "to": target, "note": clean_note}, stamp)
        return asset_view(fetch_ref(conn, "facility asset", ref))
