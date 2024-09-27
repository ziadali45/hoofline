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


def _row_conn(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "package ref", max_length=20)
    row = conn.execute(_SELECT + " WHERE p.ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("lesson package not found", detail=cleaned)
    return dict(row)


def sell_package(
    store: Store,
    *,
    actor: str,
    owner_ref: str,
    type_code: str,
    credits_total: int,
    expires_on: str,
    price_cents: int,
    today: str | None = None,
) -> dict[str, object]:
    """Sell a prepaid package; an already-expired package is rejected."""
    who = require_actor(actor)
    credits = require_int(credits_total, "credits_total", minimum=1, maximum=MAX_CREDITS)
    expires = parse_iso_date(expires_on, "expires_on")
    if expires < (parse_iso_date(today, "today") if today else _today()):
        raise ConflictError("package expiry is already in the past", detail=expires)
    price = require_money_cents(price_cents, "price_cents")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        owner = usable_owner(conn, owner_ref)
        lesson_type = fetch_type(conn, type_code)
        ref = new_reference("PKG")
        conn.execute(
            "INSERT INTO lesson_packages (ref, owner_id, type_id, credits_total,"
            " credits_used, expires_on, price_cents, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)",
            (ref, owner["id"], lesson_type["id"], credits, expires, price, stamp, who, stamp, who),
        )
        audit(conn, who, "lesson_package.sell", ref, {"credits_total": credits}, stamp)
        row = _row_conn(conn, ref)
    return package_view(row, today=today)


def package_balance(store: Store, ref: str, *, today: str | None = None) -> dict[str, object]:
    if today is not None:
        parse_iso_date(today, "today")
    with store.transaction() as conn:
        return package_view(_row_conn(conn, ref), today=today)


_SORTS = {"ref": "p.ref", "expires_on": "p.expires_on", "credits_remaining": "remaining"}


def list_packages(
    store: Store,
    *,
    page: Page,
    sort: str = "expires_on",
    owner_ref: str | None = None,
) -> dict[str, object]:
    """Paged packages, optionally for one owner (by ``OWN-`` ref)."""
    where = ""
    params: tuple[object, ...] = ()
    if owner_ref is not None:
        where, params = " WHERE o.ref = ?", (require_text(owner_ref, "owner ref", max_length=20),)
    select = (
        "SELECT p.*, o.ref AS owner_ref, t.code AS type_code,"
        " p.credits_total - p.credits_used AS remaining"
    )
    rows = paged(
        store,
        select=select,
        from_where=f"lesson_packages p JOIN owners o ON o.id = p.owner_id"
        f" JOIN lesson_types t ON t.id = p.type_id{where}",
        params=params,
        order="p.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(
        store,
        f"lesson_packages p JOIN owners o ON o.id = p.owner_id{where}",
        params,
    )
    return page_of([package_view(r) for r in rows], count, page)


def reserve_credit(
    conn: sqlite3.Connection,
    *,
    package_ref: str,
    owner_ids: set[int],
    type_id: int,
    lesson_date: str,
    stamp: str,
    actor: str,
) -> dict[str, object]:
    """Reserve one credit inside the booking transaction, or conflict.

    The package owner must be one of the riders, the type must
    match, the package must not expire before the lesson date,
    and a credit must remain. Nothing is clamped or skipped.
    """
    package = fetch_ref(conn, "package", package_ref)
    if int(str(package["owner_id"])) not in owner_ids:
        raise ConflictError("package owner is not a rider", detail=str(package["ref"]))
    if int(str(package["type_id"])) != type_id:
        raise ConflictError("package is for a different lesson type", detail=str(package["ref"]))
    if str(package["expires_on"]) < lesson_date:
        raise ConflictError("package credits expired before the lesson", detail=str(package["ref"]))
    if int(str(package["credits_used"])) >= int(str(package["credits_total"])):
        raise ConflictError("package has no credits remaining", detail=str(package["ref"]))
    conn.execute(
        "UPDATE lesson_packages SET credits_used = credits_used + 1,"
        " updated_at = ?, updated_by = ? WHERE id = ?",
        (stamp, actor, package["id"]),
    )
    return package


def refund_credit(conn: sqlite3.Connection, package_id: int, *, stamp: str, actor: str) -> None:
    cur = conn.execute(
        "UPDATE lesson_packages SET credits_used = credits_used - 1,"
        " updated_at = ?, updated_by = ? WHERE id = ? AND credits_used > 0",
        (stamp, actor, package_id),
    )
    if cur.rowcount != 1:
        raise ConflictError("package credit cannot be refunded", detail=str(package_id))
