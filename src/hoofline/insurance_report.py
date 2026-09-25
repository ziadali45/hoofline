"""Insurance reports: attention, metrics, and health (see docs)."""

from __future__ import annotations

from hoofline import facility_common as fc
from hoofline import insurance_claims as claims
from hoofline import insurance_common as ic
from hoofline import insurance_policies as policies
from hoofline import insurance_renewals as renewals
from hoofline.records import (
    Page,
    counts_by_status,
    invariant_counts,
    invariant_health,
    missing_health,
    table_present,
    total,
)
from hoofline.records import sum_sql as _sum
from hoofline.store import Store
from hoofline.validation import parse_iso_date


def attention_report(store: Store, *, today: str) -> dict[str, object]:
    """Everything insurance-shaped needing action on ``today``."""
    day = parse_iso_date(today, "today")
    warn_until = fc.add_days(day, ic.EXPIRY_WARN_DAYS)
    aged_before = fc.add_days(day, -ic.CLAIM_AGE_DAYS)
    page = Page(limit=500)
    expiring = policies.list_policies(store, page=page, status="active", expiring_before=warn_until)
    lapsed = policies.list_policies(store, page=page, status="lapsed")
    due = renewals.list_renewals(store, page=page, due_before=warn_until)
    raw_due = due["items"]
    if not isinstance(raw_due, list):
        raise TypeError("raw_due must be a list")
    due_items = [
        item
        for item in raw_due
        if isinstance(item, dict) and item["status"] in ("pending", "offered")
    ]
    with store.transaction() as conn:
        aged = [
            claims.claim_view(dict(row))
            for row in conn.execute(
                claims.CLAIM_SELECT + " WHERE k.status IN ('submitted', 'under_review')"
                " AND k.reported_on < ? ORDER BY k.reported_on, k.ref",
                (aged_before,),
            ).fetchall()
        ]
        unpaid = ic.sum_cents(
            conn,
            "SELECT COALESCE(SUM(k.approved_cents), 0) FROM insurance_claims k"
            " WHERE k.status IN ('approved', 'partially_approved')",
            (),
        )
        paid = ic.sum_cents(
            conn,
            "SELECT COALESCE(SUM(amount_cents), 0) FROM insurance_payouts y"
            " JOIN insurance_claims k ON k.id = y.claim_id"
            " WHERE y.status = 'recorded'"
            " AND k.status IN ('approved', 'partially_approved')",
            (),
        )
    return {
        "today": day,
        "expiring_policies": expiring["items"],
        "expiring_count": expiring["total"],
        "lapsed_policies": lapsed["items"],
        "lapsed_count": lapsed["total"],
        "aged_claims": aged,
        "aged_claim_count": len(aged),
        "renewals_due": due_items,
        "renewals_due_count": len(due_items),
        "unpaid_approved_cents": unpaid - paid,
    }


def insurance_tables_present(store: Store) -> bool:
    return table_present(store, "insurance_policies")


def insurance_metrics(store: Store) -> dict[str, object]:
    active = " FROM insurance_policies WHERE status = 'active'"
    names = ("policies", "coverage", "claims", "renewals")
    tables = tuple((name, f"insurance_{name}") for name in names)
    return {
        **{f"{name}_total": total(store, table) for name, table in tables},
        **{
            f"{name}_by_status": counts_by_status(store, table)
            for name, table in tables
            if name != "coverage"
        },
        "coverage_by_kind": counts_by_status(store, "insurance_coverage", column="kind"),
        "claims_open": total(store, "insurance_claims WHERE status IN " + ic.OPEN_CLAIMS_SQL),
        **{
            f"active_{name}_cents": _sum(store, f"{name}_cents" + active)
            for name in ("premium", "sum_insured")
        },
        "claimed_cents": _sum(store, "claimed_cents FROM insurance_claims"),
        "approved_cents": _sum(
            store, "approved_cents FROM insurance_claims WHERE status IN " + ic.APPROVED_CLAIMS_SQL
        ),
        "paid_cents": _sum(store, "amount_cents FROM insurance_payouts WHERE status = 'recorded'"),
        "voided_payout_cents": _sum(
            store, "amount_cents FROM insurance_payouts WHERE status = 'voided'"
        ),
        **invariant_counts(store, _INVARIANT_SQL),
    }


_COUNT = "SELECT COUNT(*) AS n FROM "
_INVARIANT_SQL = {
    "double_active_policies": _COUNT + "(SELECT horse_id FROM insurance_policies"
    " WHERE status = 'active' GROUP BY horse_id HAVING COUNT(*) > 1)",
    "claim_coverage_mismatch": _COUNT + "insurance_claims k JOIN insurance_coverage c"
    " ON c.id = k.coverage_id WHERE c.policy_id != k.policy_id",
    "payouts_exceed_approved": _COUNT + "(SELECT k.id FROM insurance_claims k"
    " JOIN insurance_payouts y ON y.claim_id = k.id AND y.status = 'recorded'"
    " GROUP BY k.id HAVING SUM(y.amount_cents) > k.approved_cents)",
    "paid_claim_underpaid": _COUNT + "insurance_claims k WHERE k.status = 'paid'"
    " AND (SELECT COALESCE(SUM(amount_cents), 0) FROM insurance_payouts"
    " WHERE claim_id = k.id AND status = 'recorded') != k.approved_cents",
    "approved_exceeds_limit": _COUNT + "(SELECT c.id FROM insurance_coverage c"
    " JOIN insurance_claims k ON k.coverage_id = c.id AND k.status IN "
    + ic.APPROVED_CLAIMS_SQL
    + " GROUP BY c.id HAVING SUM(k.approved_cents) > c.limit_cents)",
    "successor_horse_mismatch": _COUNT + "insurance_renewals r"
    " JOIN insurance_policies p ON p.id = r.policy_id"
    " JOIN insurance_policies s ON s.id = r.successor_policy_id WHERE s.horse_id != p.horse_id",
    "active_without_coverage": _COUNT + "insurance_policies p WHERE p.status = 'active'"
    " AND NOT EXISTS (SELECT 1 FROM insurance_coverage c WHERE c.policy_id = p.id"
    " AND c.status = 'active')",
    "claim_outside_term": _COUNT + "insurance_claims k JOIN insurance_policies p"
    " ON p.id = k.policy_id WHERE k.incident_on < p.starts_on OR k.incident_on > p.ends_on",
}


def insurance_health(store: Store, *, today: str) -> dict[str, object]:
    """Broken invariants are errors; attention items are warnings."""
    if not insurance_tables_present(store):
        return missing_health("insurance", status="error")
    metrics = insurance_metrics(store)
    broken = invariant_health("insurance", metrics, tuple(_INVARIANT_SQL))
    if broken is not None:
        return {**broken, "metrics": metrics}
    attention = attention_report(store, today=today)
    counts = {
        key: int(str(attention[key]))
        for key in ("expiring_count", "lapsed_count", "aged_claim_count", "renewals_due_count")
    }
    unpaid = int(str(attention["unpaid_approved_cents"]))
    detail = (
        f"{metrics['policies_total']} policies, {metrics['claims_open']} claims open,"
        f" {counts['expiring_count']} expiring, {counts['lapsed_count']} lapsed,"
        f" {counts['aged_claim_count']} aged claims,"
        f" {counts['renewals_due_count']} renewals due, {unpaid} cents unpaid"
    )
    warn = any(counts.values()) or unpaid > 0
    return {"status": "warn" if warn else "ok", "detail": detail, "metrics": metrics}
