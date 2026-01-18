"""Insurance reports: attention, metrics, and health (see docs)."""

from __future__ import annotations

from hoofline import facility_common as fc
from hoofline import insurance_claims as claims
from hoofline import insurance_common as ic
from hoofline import insurance_policies as policies
from hoofline import insurance_renewals as renewals
from hoofline.records import Page, counts_by_status, invariant_health, missing_health
from hoofline.records import scalar_int, table_present, total
from hoofline.store import Store
from hoofline.validation import parse_iso_date


def attention_report(store: Store, *, today: str) -> dict[str, object]:
    """Everything insurance-shaped needing action on ``today``."""
    day = parse_iso_date(today, "today")
    warn_until = fc.add_days(day, ic.EXPIRY_WARN_DAYS)
    aged_before = fc.add_days(day, -ic.CLAIM_AGE_DAYS)
    page = Page(limit=500)
    expiring = policies.list_policies(store, page=page, status="active",
                                      expiring_before=warn_until)
    lapsed = policies.list_policies(store, page=page, status="lapsed")
    due = renewals.list_renewals(store, page=page, due_before=warn_until)
    due_items = [item for item in due["items"]
                 if isinstance(item, dict) and item["status"] in ("pending", "offered")]
    with store.transaction() as conn:
        aged = [claims.claim_view(dict(row)) for row in conn.execute(
            "SELECT k.*, p.ref AS policy_ref, p.excess_cents AS policy_excess_cents,"
            " c.ref AS coverage_ref, c.kind AS coverage_kind,"
            " c.limit_cents AS coverage_limit_cents,"
            " c.excess_cents AS coverage_excess_cents, h.ref AS horse_ref,"
            " h.name AS horse_name, 0 AS paid_cents FROM insurance_claims k"
            " JOIN insurance_policies p ON p.id = k.policy_id"
            " JOIN insurance_coverage c ON c.id = k.coverage_id"
            " JOIN horses h ON h.id = p.horse_id"
            " WHERE k.status IN ('submitted', 'under_review') AND k.reported_on < ?"
            " ORDER BY k.reported_on, k.ref", (aged_before,)).fetchall()]
        unpaid = ic.sum_cents(
            conn, "SELECT COALESCE(SUM(k.approved_cents), 0) FROM insurance_claims k"
                  " WHERE k.status IN ('approved', 'partially_approved')", ())
        paid = ic.sum_cents(
            conn, "SELECT COALESCE(SUM(amount_cents), 0) FROM insurance_payouts y"
                  " JOIN insurance_claims k ON k.id = y.claim_id"
                  " WHERE y.status = 'recorded'"
                  " AND k.status IN ('approved', 'partially_approved')", ())
    return {"today": day, "expiring_policies": expiring["items"],
            "expiring_count": expiring["total"], "lapsed_policies": lapsed["items"],
            "lapsed_count": lapsed["total"], "aged_claims": aged,
            "aged_claim_count": len(aged), "renewals_due": due_items,
            "renewals_due_count": len(due_items),
            "unpaid_approved_cents": unpaid - paid}
