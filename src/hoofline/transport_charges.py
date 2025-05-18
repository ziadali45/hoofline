"""Transport charges (migration 64): compute, split, finalize, show.

Total = ``base_cents`` snapshot + mileage
``round_half_up(per_km_cents * total_km_x10 / 10)`` over all journey
legs + hire-box rent (snapshot daily rate times whole hire days,
part-days rounding up). The total splits equally among the booking
horses' primary owners (booking owner when a horse has no primary),
distinct by owner, sorted by owner ref; remainder cents go to the
first owner in ref order, so shares always sum to the total.

Before a terminal state the charge is a live preview. Completion
finalizes ``share`` rows; cancellation/no-show finalize fee rows at
the stored bp (0 / 5000 / 10000). Finalized rows are the record:
reprints read them, never recompute.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.store import Store
from hoofline.transport_common import (
    audit,
    booking_boxes,
    bp_share_cents,
    fetch_ref,
    hire_days,
    mileage_cents,
    split_cents,
)


def total_km_x10(conn: sqlite3.Connection, booking_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(distance_km_x10), 0) FROM journey_legs WHERE booking_id = ?",
        (booking_id,),
    ).fetchone()
    return int(row[0])


def charge_components(conn: sqlite3.Connection, booking: dict[str, object]) -> dict[str, int]:
    """Base/mileage/hire/total cents for a booking, exact integers."""
    km_x10 = total_km_x10(conn, int(str(booking["id"])))
    days = hire_days(str(booking["starts_at"]), str(booking["ends_at"]))
    hire = sum(
        int(str(box["daily_cents"])) * days for box in booking_boxes(conn, int(str(booking["id"])))
    )
    base = int(str(booking["base_cents"]))
    mileage = mileage_cents(int(str(booking["per_km_cents"])), km_x10)
    return {
        "base_cents": base,
        "mileage_cents": mileage,
        "hire_cents": hire,
        "total_cents": base + mileage + hire,
        "total_km_x10": km_x10,
        "hire_days": days,
    }


def split_owners(conn: sqlite3.Connection, booking: dict[str, object]) -> list[dict[str, object]]:
    """Distinct owners the charge splits among, sorted by ref.

    Each booking horse contributes its primary owner
    (``horse_owners.is_primary``); a horse without one falls back to
    the booking owner. One owner with several horses gets one share.
    """
    rows = conn.execute(
        "SELECT DISTINCT o.id, o.ref, o.display_name FROM booking_horses bh"
        " LEFT JOIN horse_owners ho ON ho.horse_id = bh.horse_id AND ho.is_primary = 1"
        " JOIN owners o ON o.id = COALESCE(ho.owner_id, ?)"
        " WHERE bh.booking_id = ? ORDER BY o.ref",
        (booking["owner_id"], booking["id"]),
    ).fetchall()
    owners = [dict(row) for row in rows]
    if not owners:
        raise ConflictError("booking has no horses to charge", detail=str(booking["ref"]))
    return owners


def preview_shares(
    conn: sqlite3.Connection, booking: dict[str, object], amount_cents: int
) -> list[dict[str, object]]:
    owners = split_owners(conn, booking)
    by_ref = {str(owner["ref"]): owner for owner in owners}
    return [
        {"owner_ref": ref, "owner_name": str(by_ref[ref]["display_name"]), "amount_cents": cents}
        for ref, cents in split_cents(amount_cents, list(by_ref))
    ]


def stored_charges(conn: sqlite3.Connection, booking_id: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT c.code, c.amount_cents, c.bp, o.ref AS owner_ref,"
        " o.display_name AS owner_name FROM transport_charges c"
        " JOIN owners o ON o.id = c.owner_id WHERE c.booking_id = ?"
        " ORDER BY c.code, o.ref",
        (booking_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def finalize_charges(
    conn: sqlite3.Connection,
    booking: dict[str, object],
    *,
    actor: str,
    stamp: str,
    code: str,
    bp: int | None,
) -> int:
    """Write final per-owner rows in the caller's transaction.

    ``share`` finalizes the full total; fee codes finalize the bp
    share. Stored rows are immutable: finalizing twice conflicts.
    """
    existing = stored_charges(conn, int(str(booking["id"])))
    if existing:
        raise ConflictError("charges already finalized", detail=str(booking["ref"]))
    total = charge_components(conn, booking)["total_cents"]
    amount = total if bp is None else bp_share_cents(total, bp)
    owners = split_owners(conn, booking)
    by_ref = {str(owner["ref"]): owner for owner in owners}
    for ref, cents in split_cents(amount, list(by_ref)):
        conn.execute(
            "INSERT INTO transport_charges (booking_id, owner_id, code, amount_cents, bp,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (booking["id"], by_ref[ref]["id"], code, cents, bp, stamp, actor, stamp, actor),
        )
    audit(
        conn,
        actor,
        f"transport.charge.{code}",
        str(booking["ref"]),
        {"amount_cents": amount, "bp": bp, "owners": len(owners)},
        stamp,
    )
    return amount


def show_charge(store: Store, ref: str) -> dict[str, object]:
    """Charge breakdown: preview before terminal, stored rows after."""
    with store.transaction() as conn:
        booking = fetch_ref(conn, "transport booking", ref)
        components = charge_components(conn, booking)
        stored = stored_charges(conn, int(str(booking["id"])))
        if stored:
            shares = [
                {
                    "owner_ref": str(row["owner_ref"]),
                    "owner_name": str(row["owner_name"]),
                    "amount_cents": int(str(row["amount_cents"])),
                }
                for row in stored
            ]
            code, bp, finalized = str(stored[0]["code"]), stored[0]["bp"], True
            amount = sum(int(str(row["amount_cents"])) for row in stored)
        else:
            shares = preview_shares(conn, booking, components["total_cents"])
            code, amount, bp, finalized = "share", components["total_cents"], None, False
    return {
        "booking_ref": str(booking["ref"]),
        "status": str(booking["status"]),
        **components,
        "code": code,
        "bp": bp,
        "amount_cents": amount,
        "finalized": finalized,
        "shares": shares,
    }
