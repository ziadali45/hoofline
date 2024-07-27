"""Livery contracts: creation, reads, and lifecycle (migration 25).

A contract binds one horse to one of its (co-)owners under a package
(full/part/grass/retirement/rehab) at a monthly price in USD cents.
Drafts may multiply; at most one contract per horse is live
(active/suspended/notice), enforced in the transaction and by a
partial unique index. History is never edited: package and price
changes are dated rows (see :mod:`hoofline.contract_changes`).
"""

from __future__ import annotations

import sqlite3

from hoofline import contract_common as cc
from hoofline.errors import ConflictError, ValidationError
from hoofline.horses import fetch_horse
from hoofline.owners import fetch_owner
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
)


def validate_terms(
    *, package: str, monthly_cents: int, starts_on: str, ends_on: str | None, notice_days: int
) -> dict[str, object]:
    """Validate the commercial terms shared by create and change."""
    starts = parse_iso_date(starts_on, "starts_on")
    ends = parse_iso_date(ends_on, "ends_on") if ends_on is not None else None
    if ends is not None and ends <= starts:
        raise ValidationError("ends_on must be after starts_on", detail=f"{starts}..{ends}")
    monthly = require_money_cents(monthly_cents, "monthly_cents")
    if monthly == 0 or monthly > cc.MAX_MONTHLY_CENTS:
        raise ValidationError(
            "monthly_cents must be positive", detail=f"{monthly} (max {cc.MAX_MONTHLY_CENTS})"
        )
    return {
        "package": require_choice(package, "package", cc.PACKAGES),
        "monthly_cents": monthly,
        "starts_on": starts,
        "ends_on": ends,
        "notice_days": require_int(
            notice_days, "notice_days", minimum=0, maximum=cc.MAX_NOTICE_DAYS
        ),
    }


def create_contract(
    store: Store,
    *,
    actor: str,
    horse_ref: str,
    owner_ref: str,
    package: str,
    monthly_cents: int,
    starts_on: str,
    ends_on: str | None,
    notice_days: int,
) -> dict[str, object]:
    """Create a draft contract; activation is a separate transition."""
    who = require_actor(actor)
    terms = validate_terms(
        package=package,
        monthly_cents=monthly_cents,
        starts_on=starts_on,
        ends_on=ends_on,
        notice_days=notice_days,
    )
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, horse_ref)
        owner = fetch_owner(conn, owner_ref)
        cc.check_parties(conn, int(str(horse["id"])), int(str(owner["id"])))
        ref = cc.insert_contract(conn, who, stamp, horse, owner, terms)
        view = cc.fetch_view(conn, ref)
        cc.audit_contract(conn, who, "contract.create", view, {"package": terms["package"]}, stamp)
    return view


def get_contract(store: Store, ref: str) -> dict[str, object]:
    """One contract view by reference (read path)."""
    return cc.fetch_view(store.conn, ref)


_SORTS = {
    "ref": "c.ref",
    "starts_on": "c.starts_on",
    "ends_on": "c.ends_on",
    "monthly_cents": "c.monthly_cents",
    "status": "c.status",
    "package": "c.package",
    "created_at": "c.created_at",
}


def list_contracts(
    store: Store,
    *,
    page: Page,
    sort: str = "starts_on",
    status: str | None = None,
    package: str | None = None,
    horse_ref: str | None = None,
    owner_ref: str | None = None,
) -> dict[str, object]:
    """Bounded contract page; filters are exact, never fuzzy."""
    field, descending = require_sort(sort, tuple(_SORTS))
    clauses: list[str] = []
    params: list[object] = []
    for column, value, choices in (
        ("c.status", status, cc.STATUSES),
        ("c.package", package, cc.PACKAGES),
    ):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(require_choice(value, column[2:], choices))
    for column, value in (("h.ref", horse_ref), ("o.ref", owner_ref)):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    total_row = store.query_one(
        f"SELECT COUNT(*) AS n FROM contracts c JOIN horses h ON h.id = c.horse_id"
        f" JOIN owners o ON o.id = c.owner_id{where}",
        tuple(params),
    )
    rows = store.query(
        cc.VIEW_SELECT + where + f" ORDER BY {_SORTS[field]} "
        f"{'DESC' if descending else 'ASC'}, c.id ASC LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    views = [cc.contract_view(row) for row in rows]
    return page_of(views, int(str(total_row["n"])) if total_row else 0, page)


def transition_contract(
    store: Store, *, actor: str, ref: str, target: str, reason: str | None = None
) -> dict[str, object]:
    """Move a contract to active/suspended/cancelled along the table.

    Notice and ending carry dates and live in
    :mod:`hoofline.contract_lifecycle`; asking for them here is a
    validation error, never a silent shortcut.
    """
    who = require_actor(actor)
    clean_target = require_choice(target, "status", cc.STATUSES)
    if clean_target in ("notice", "ended", "draft"):
        raise ValidationError(
            f"use the dedicated command to reach {clean_target}", detail=clean_target
        )
    clean_reason = optional_text(reason, "reason")
    if clean_target in ("suspended", "cancelled") and clean_reason is None:
        raise ValidationError(f"reason is required to reach {clean_target}")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        contract = cc.fetch_contract(conn, ref)
        cc.require_transition(contract, clean_target)
        if clean_target == "active":
            _check_activation(conn, contract)
        conn.execute(
            "UPDATE contracts SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (clean_target, stamp, who, contract["id"]),
        )
        view = cc.fetch_view(conn, ref)
        detail: dict[str, object] = {"from": contract["status"], "to": clean_target}
        if clean_reason is not None:
            detail["reason"] = clean_reason
        cc.audit_contract(conn, who, f"contract.{clean_target}", view, detail, stamp)
    return view


def _check_activation(conn: sqlite3.Connection, contract: dict[str, object]) -> None:
    """Activation re-checks parties and the one-live-contract rule."""
    cc.check_parties(conn, int(str(contract["horse_id"])), int(str(contract["owner_id"])))
    live = cc.live_contract_for_horse(
        conn, int(str(contract["horse_id"])), exclude_id=int(str(contract["id"]))
    )
    if live is not None:
        raise ConflictError("horse already has a live contract", detail=str(live["ref"]))


def activate_contract(store: Store, *, actor: str, ref: str) -> dict[str, object]:
    """Draft (or suspended) to active, with the activation guard."""
    return transition_contract(store, actor=actor, ref=ref, target="active")


def suspend_contract(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Active to suspended; a reason is required and audited.

    A suspended contract is not billable (see BILLABLE_STATUSES).
    """
    return transition_contract(store, actor=actor, ref=ref, target="suspended", reason=reason)


def resume_contract(store: Store, *, actor: str, ref: str) -> dict[str, object]:
    """Suspended back to active; parties are re-checked."""
    return transition_contract(store, actor=actor, ref=ref, target="active")


def cancel_contract(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Draft to cancelled (terminal); live contracts give notice."""
    return transition_contract(store, actor=actor, ref=ref, target="cancelled", reason=reason)
