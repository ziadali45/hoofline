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
            (given.isoformat(), termination, int(waive_notice), clean_reason, stamp, who,
             contract["id"]),
        )
        view = cc.fetch_view(conn, ref)
        detail: dict[str, object] = {"termination_on": termination, "waived": waive_notice}
        if clean_reason is not None:
            detail["reason"] = clean_reason
        cc.audit_contract(conn, who, "contract.notice", view, detail, stamp)
    return view
