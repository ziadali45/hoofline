"""Transport booking lifecycle: confirm, start, complete, cancel.

State machine: ``requested -> confirmed -> in_transit -> completed``,
``requested|confirmed -> cancelled``, ``confirmed -> no_show``.
Any other pair is a ConflictError naming from/to states. Completion
finalizes the full charge as per-owner ``share`` rows. Cancellation
at least 48h before start is free; inside 48h the fee is 5000 bp
(50%) of the total; no-show is 10000 bp (100%). The bp used is
stored on the booking and on each fee row, so reprints never drift.
Cancelled/no-show bookings free vehicle, horses, and hire boxes.
"""

from __future__ import annotations

from hoofline import validation as v
from hoofline.errors import ValidationError
from hoofline.store import Store
from hoofline.transport_charges import finalize_charges
from hoofline.transport_common import (
    BOOKING_TRANSITIONS,
    NO_SHOW_BP,
    audit,
    booking_view,
    cancellation_bp,
    check_transition,
    fetch_ref,
    stamp,
)


def _move(store: Store, *, actor: str, ref: str, target: str,
          at: str | None) -> dict[str, object]:
    who = v.require_actor(actor)
    moment = stamp(at)
    with store.transaction() as conn:
        booking = fetch_ref(conn, "transport booking", ref)
        check_transition(BOOKING_TRANSITIONS, "transport booking",
                         str(booking["status"]), target)
        conn.execute(
            "UPDATE transport_bookings SET status = ?, updated_at = ?, updated_by = ?"
            " WHERE id = ?",
            (target, moment, who, booking["id"]),
        )
        audit(conn, who, f"transport.{target}", str(booking["ref"]), {}, moment)
        return booking_view(conn, fetch_ref(conn, "transport booking", ref))


def confirm_booking(store: Store, *, actor: str, ref: str,
                    at: str | None = None) -> dict[str, object]:
    """``requested -> confirmed``: the yard commits vehicle and driver."""
    return _move(store, actor=actor, ref=ref, target="confirmed", at=at)


def start_booking(store: Store, *, actor: str, ref: str,
                  at: str | None = None) -> dict[str, object]:
    """``confirmed -> in_transit``: horses loaded, route freezes."""
    return _move(store, actor=actor, ref=ref, target="in_transit", at=at)


def complete_booking(store: Store, *, actor: str, ref: str,
                     at: str | None = None) -> dict[str, object]:
    """``in_transit -> completed``; finalizes the full charge split."""
    who = v.require_actor(actor)
    moment = stamp(at)
    with store.transaction() as conn:
        booking = fetch_ref(conn, "transport booking", ref)
        check_transition(BOOKING_TRANSITIONS, "transport booking",
                         str(booking["status"]), "completed")
        amount = finalize_charges(conn, booking, actor=who, stamp=moment,
                                  code="share", bp=None)
        conn.execute(
            "UPDATE transport_bookings SET status = 'completed',"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (moment, who, booking["id"]),
        )
        audit(conn, who, "transport.completed", str(booking["ref"]),
              {"amount_cents": amount}, moment)
        view = booking_view(conn, fetch_ref(conn, "transport booking", ref))
    view["amount_cents"] = amount
    return view


def _end_with_fee(store: Store, *, actor: str, ref: str, target: str,
                  at: str | None, reason: str | None) -> dict[str, object]:
    who = v.require_actor(actor)
    moment = stamp(at)
    clean_reason = v.optional_text(reason, "reason")
    with store.transaction() as conn:
        booking = fetch_ref(conn, "transport booking", ref)
        check_transition(BOOKING_TRANSITIONS, "transport booking",
                         str(booking["status"]), target)
        if target == "no_show":
            bp, code = NO_SHOW_BP, "no_show_fee"
        else:
            bp = cancellation_bp(str(booking["starts_at"]), moment)
            code = "cancellation_fee"
        amount = finalize_charges(conn, booking, actor=who, stamp=moment,
                                  code=code, bp=bp)
        conn.execute(
            "UPDATE transport_bookings SET status = ?, cancel_reason = ?,"
            " cancelled_at = ?, fee_bp = ?, updated_at = ?, updated_by = ?"
            " WHERE id = ?",
            (target, clean_reason, moment, bp, moment, who, booking["id"]),
        )
        audit(conn, who, f"transport.{target}", str(booking["ref"]),
              {"fee_bp": bp, "amount_cents": amount, "reason": clean_reason}, moment)
        view = booking_view(conn, fetch_ref(conn, "transport booking", ref))
    view["fee_cents"] = amount
    return view


def cancel_booking(store: Store, *, actor: str, ref: str,
                   at: str | None = None, reason: str | None = None) -> dict[str, object]:
    """``requested|confirmed -> cancelled`` with the 48h fee rule.

    Exactly 48h before start still counts as free; one second
    inside the window charges 5000 bp of the total charge.
    """
    return _end_with_fee(store, actor=actor, ref=ref, target="cancelled",
                         at=at, reason=reason)


def no_show_booking(store: Store, *, actor: str, ref: str,
                    at: str | None = None, reason: str | None = None) -> dict[str, object]:
    """``confirmed -> no_show``; the full charge (10000 bp) is due."""
    return _end_with_fee(store, actor=actor, ref=ref, target="no_show",
                         at=at, reason=reason)


def note_booking(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Record why a booking ended, without changing its state.

    Only cancelled/no-show bookings take an end note; the reason is
    required text, never blanked silently.
    """
    who = v.require_actor(actor)
    clean = v.require_text(reason, "reason")
    moment = stamp(None)
    with store.transaction() as conn:
        booking = fetch_ref(conn, "transport booking", ref)
        if booking["status"] not in ("cancelled", "no_show"):
            raise ValidationError(
                "only cancelled or no-show bookings take an end note",
                detail=str(booking["status"]),
            )
        conn.execute(
            "UPDATE transport_bookings SET cancel_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (clean, moment, who, booking["id"]),
        )
        audit(conn, who, "transport.note", str(booking["ref"]), {"reason": clean}, moment)
        return booking_view(conn, fetch_ref(conn, "transport booking", ref))
