"""Journey legs (migration 63): the driven route of a booking.

Legs append while ``requested``/``confirmed`` and freeze once in
transit. ``distance_km_x10`` is exact tenths of a kilometre; a leg
must sit inside the booking window and not depart before the
previous leg arrives. Mileage sums legs (see transport_charges).
"""

from __future__ import annotations

import sqlite3

from hoofline import validation as v
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.transport_common import MAX_DISTANCE_KM_X10, audit, fetch_ref, parse_stamp


def leg_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "seq": int(str(row["seq"])),
        "from_place": str(row["from_place"]),
        "to_place": str(row["to_place"]),
        "distance_km_x10": int(str(row["distance_km_x10"])),
        "depart_at": str(row["depart_at"]),
        "arrive_at": str(row["arrive_at"]),
    }


def list_legs(conn: sqlite3.Connection, booking_id: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT * FROM journey_legs WHERE booking_id = ? ORDER BY seq", (booking_id,)
    ).fetchall()
    return [leg_view(dict(row)) for row in rows]


def add_leg(
    store: Store,
    *,
    actor: str,
    ref: str,
    from_place: str,
    to_place: str,
    distance_km_x10: int,
    depart_at: str,
    arrive_at: str,
) -> dict[str, object]:
    """Append the next leg to a requested/confirmed booking."""
    who = v.require_actor(actor)
    origin = v.require_text(from_place, "from_place", max_length=120)
    destination = v.require_text(to_place, "to_place", max_length=120)
    distance = v.require_int(
        distance_km_x10, "distance_km_x10", minimum=1, maximum=MAX_DISTANCE_KM_X10
    )
    depart = v.parse_iso_datetime(depart_at, "depart_at")
    arrive = v.parse_iso_datetime(arrive_at, "arrive_at")
    if parse_stamp(arrive, "arrive_at") <= parse_stamp(depart, "depart_at"):
        raise ValidationError("arrive_at must be after depart_at", detail=f"{depart}..{arrive}")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        booking = fetch_ref(conn, "transport booking", ref)
        if booking["status"] not in ("requested", "confirmed"):
            raise ConflictError(
                f"booking in {booking['status']} cannot take legs",
                detail=str(booking["ref"]),
            )
        if depart < str(booking["starts_at"]) or arrive > str(booking["ends_at"]):
            raise ValidationError(
                "leg must sit inside the booking window",
                detail=f"{booking['starts_at']}..{booking['ends_at']}",
            )
        previous = conn.execute(
            "SELECT seq, arrive_at FROM journey_legs WHERE booking_id = ?"
            " ORDER BY seq DESC LIMIT 1",
            (booking["id"],),
        ).fetchone()
        if previous is not None and depart < str(previous[1]):
            raise ConflictError("leg departs before previous leg arrives", detail=str(previous[1]))
        seq = int(previous[0]) + 1 if previous is not None else 1
        conn.execute(
            "INSERT INTO journey_legs (booking_id, seq, from_place, to_place,"
            " distance_km_x10, depart_at, arrive_at,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                booking["id"],
                seq,
                origin,
                destination,
                distance,
                depart,
                arrive,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        audit(
            conn,
            who,
            "transport.add_leg",
            str(booking["ref"]),
            {"seq": seq, "distance_km_x10": distance},
            stamp,
        )
        legs = list_legs(conn, int(str(booking["id"])))
    return {
        "booking_ref": str(booking["ref"]),
        "legs": legs,
        "total_km_x10": sum(int(str(leg["distance_km_x10"])) for leg in legs),
    }


def booking_legs(store: Store, ref: str) -> dict[str, object]:
    """All legs of one booking with the summed distance."""
    with store.transaction() as conn:
        booking = fetch_ref(conn, "transport booking", ref)
        legs = list_legs(conn, int(str(booking["id"])))
    return {
        "booking_ref": str(booking["ref"]),
        "legs": legs,
        "total_km_x10": sum(int(str(leg["distance_km_x10"])) for leg in legs),
    }
