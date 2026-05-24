"""Scoped owner-portal views: exactly one owner's data per token.

Each view requires its scope, authenticates (logging allowed and
denied attempts), and queries strictly by the principal's owner id:
another owner's horses, invoices, or contracts can never appear.
Draft invoices stay invisible; money is integer USD cents.
"""

from __future__ import annotations

from hoofline import portal_common as pc
from hoofline.store import Store


def _bools(rows: list[dict[str, object]], key: str) -> list[dict[str, object]]:
    for row in rows:
        row[key] = bool(int(str(row[key])))
    return rows


def _sum_cents(rows: list[dict[str, object]], key: str) -> int:
    return sum(int(str(row[key])) for row in rows)


def _profile(store: Store, principal: pc.Principal) -> dict[str, object]:
    owner = store.query_one(
        "SELECT ref, kind, display_name, legal_name, email, phone, status FROM owners WHERE id = ?",
        (principal.owner_id,),
    )
    contacts = store.query(
        "SELECT channel, value, label, is_primary FROM owner_contacts"
        " WHERE owner_id = ? ORDER BY channel, is_primary DESC, id",
        (principal.owner_id,),
    )
    addresses = store.query(
        "SELECT label, line1, line2, city, region, postcode, country"
        " FROM owner_addresses WHERE owner_id = ? ORDER BY label, id",
        (principal.owner_id,),
    )
    return {"owner": owner, "contacts": _bools(contacts, "is_primary"), "addresses": addresses}


def _horses(store: Store, principal: pc.Principal) -> dict[str, object]:
    horses = store.query(
        "SELECT h.ref, h.name, h.breed, h.sex, h.birth_date, h.colour,"
        " h.height_cm, h.status, ho.share_bp, ho.is_primary FROM horse_owners ho"
        " JOIN horses h ON h.id = ho.horse_id WHERE ho.owner_id = ?"
        " ORDER BY h.name, h.id",
        (principal.owner_id,),
    )
    horses = _bools(horses, "is_primary")
    return {
        "horses": horses,
        "horse_count": len(horses),
        "resident_count": sum(1 for h in horses if h["status"] == "resident"),
    }


def _invoices(store: Store, principal: pc.Principal) -> dict[str, object]:
    rows = store.query(
        "SELECT ref, kind, period_start, period_end, issued_on, due_on, status,"
        " total_cents, paid_cents, credited_cents,"
        " total_cents - paid_cents - credited_cents AS outstanding_cents"
        " FROM invoices WHERE owner_id = ? AND status != 'draft'"
        " ORDER BY due_on IS NULL, due_on, id",
        (principal.owner_id,),
    )
    open_rows = [r for r in rows if r["status"] in ("issued", "part_paid", "overdue")]
    return {
        "invoices": rows,
        "invoice_count": len(rows),
        "outstanding_cents": _sum_cents(open_rows, "outstanding_cents"),
        "overdue_count": sum(1 for r in rows if r["status"] == "overdue"),
    }


def _contracts(store: Store, principal: pc.Principal) -> dict[str, object]:
    rows = store.query(
        "SELECT c.ref, h.ref AS horse_ref, h.name AS horse_name, c.package,"
        " c.monthly_cents, c.starts_on, c.ends_on, c.notice_days, c.status"
        " FROM contracts c JOIN horses h ON h.id = c.horse_id"
        " WHERE c.owner_id = ? ORDER BY c.starts_on, c.id",
        (principal.owner_id,),
    )
    live = [r for r in rows if r["status"] in ("active", "suspended", "notice")]
    return {
        "contracts": rows,
        "contract_count": len(rows),
        "monthly_live_cents": _sum_cents(live, "monthly_cents"),
    }


def _requests(store: Store, principal: pc.Principal) -> dict[str, object]:
    rows = store.query(
        "SELECT * FROM portal_requests WHERE owner_id = ? ORDER BY id DESC LIMIT 50",
        (principal.owner_id,),
    )
    views = [pc.request_view(store.conn, row) for row in rows]
    return {
        "requests": views,
        "request_count": len(views),
        "pending_count": sum(1 for v in views if v["status"] == "pending"),
    }


_VIEWS = {
    "profile": _profile,
    "horses": _horses,
    "invoices": _invoices,
    "contracts": _contracts,
    "requests": _requests,
}


def portal_view(
    store: Store, raw_token: str, *, scope: str, at: str | None = None
) -> dict[str, object]:
    """One scoped view for the token's owner; scope is mandatory."""
    clean_scope = pc.validate_scopes((scope,))[0]
    principal = pc.authenticated(
        store, raw_token, action="view", scope=clean_scope, at=pc.stamp(at)
    )
    return {
        "scope": clean_scope,
        "owner_ref": principal.owner_ref,
        **_VIEWS[clean_scope](store, principal),
    }
