"""Contract notice and ending: ``active|suspended -> notice -> ended``.

Termination respects the notice period (``termination_on >= today +
notice_days``) unless waived with a stored, audited reason.
"""

from __future__ import annotations

from datetime import date, timedelta

from hoofline import contract_common as cc
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.validation import optional_text, parse_iso_date, require_actor


def give_notice(
    store: Store,
    *,
    actor: str,
    ref: str,
    termination_on: str,
    waive_notice: bool = False,
    reason: str | None = None,
    today: date | None = None,
) -> dict[str, object]:
    """Move a live contract to notice with a termination date."""
    who = require_actor(actor)
    if not isinstance(waive_notice, bool):
        raise ValidationError("waive_notice must be true or false", detail=repr(waive_notice))
    termination = parse_iso_date(termination_on, "termination_on")
    clean_reason = optional_text(reason, "reason")
    if waive_notice and clean_reason is None:
        raise ValidationError("waiving notice requires a reason")
    given = cc.resolve_today(today)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        contract = cc.fetch_contract(conn, ref)
        cc.require_transition(contract, "notice")
        _check_termination(contract, termination, given, waive_notice)
        conn.execute(
            "UPDATE contracts SET status = 'notice', notice_given_on = ?,"
            " termination_on = ?, notice_waived = ?, notice_waiver_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (
                given.isoformat(),
                termination,
                int(waive_notice),
                clean_reason,
                stamp,
                who,
                contract["id"],
            ),
        )
        view = cc.fetch_view(conn, ref)
        detail: dict[str, object] = {"termination_on": termination, "waived": waive_notice}
        if clean_reason is not None:
            detail["reason"] = clean_reason
        cc.audit_contract(conn, who, "contract.notice", view, detail, stamp)
    return view


def _check_termination(
    contract: dict[str, object], termination: str, given: date, waived: bool
) -> None:
    """Termination date against start, fixed end, and notice period."""
    if termination <= str(contract["starts_on"]):
        raise ValidationError("termination_on must be after starts_on", detail=termination)
    ends_on = contract["ends_on"]
    if ends_on is not None and termination > str(ends_on):
        raise ValidationError("termination_on is after the contract ends_on", detail=termination)
    earliest = given + timedelta(days=int(str(contract["notice_days"])))
    if not waived and date.fromisoformat(termination) < earliest:
        raise ConflictError(
            "termination is inside the notice period",
            detail=f"earliest {earliest.isoformat()} ({contract['notice_days']} days)",
        )
    if date.fromisoformat(termination) < given:
        raise ValidationError("termination_on is in the past", detail=termination)


def end_contract(
    store: Store,
    *,
    actor: str,
    ref: str,
    ended_on: str,
    today: date | None = None,
) -> dict[str, object]:
    """Notice to ended, on or after the termination date only."""
    who = require_actor(actor)
    ended = parse_iso_date(ended_on, "ended_on")
    if date.fromisoformat(ended) > cc.resolve_today(today):
        raise ValidationError("ended_on must not be in the future", detail=ended)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        contract = cc.fetch_contract(conn, ref)
        cc.require_transition(contract, "ended")
        if ended < str(contract["termination_on"]):
            raise ConflictError(
                "contract cannot end before its termination date",
                detail=f"{ended} < {contract['termination_on']}",
            )
        conn.execute(
            "UPDATE contracts SET status = 'ended', ended_on = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (ended, stamp, who, contract["id"]),
        )
        view = cc.fetch_view(conn, ref)
        cc.audit_contract(conn, who, "contract.ended", view, {"ended_on": ended}, stamp)
    return view
