"""Livery metrics and invariant health (migrations 25-29)."""

from __future__ import annotations

from datetime import date, timedelta

from hoofline.contract_common import resolve_today
from hoofline.store import Store


def _counts(store: Store, column: str) -> dict[str, int]:
    rows = store.query(f"SELECT {column} AS key, COUNT(*) AS n FROM contracts GROUP BY {column}")
    return {str(row["key"]): int(str(row["n"])) for row in rows}


def livery_metrics(store: Store, *, today: date | None = None) -> dict[str, object]:
    """Aggregate contract, revenue, deposit, and notice counters."""
    day = resolve_today(today)
    billable = store.query_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(monthly_cents), 0) AS cents"
        " FROM contracts WHERE status IN ('active', 'notice')"
    )
    extras = store.query_one(
        "SELECT COALESCE(SUM(s.qty * s.unit_cents), 0) AS cents"
        " FROM contract_services s JOIN contracts c ON c.id = s.contract_id"
        " WHERE s.status = 'active' AND c.status IN ('active', 'notice')"
    )
    deposits = store.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS held,"
        " COALESCE(SUM(returned_cents), 0) AS returned,"
        " (SELECT COALESCE(SUM(amount_cents), 0) FROM deposit_deductions) AS deducted"
        " FROM deposits"
    )
    soon = (day + timedelta(days=30)).isoformat()
    alerts = store.query_one(
        "SELECT (SELECT COUNT(*) FROM contracts WHERE status = 'notice'"
        " AND termination_on <= ?) AS notice_soon,"
        " (SELECT COUNT(*) FROM contract_changes WHERE status = 'pending'"
        " AND effective_on <= ?) AS pending_due",
        (soon, day.isoformat()),
    )
    by_status = _counts(store, "status")
    base = int(str(billable["cents"])) if billable else 0
    extras_cents = int(str(extras["cents"])) if extras else 0
    held = int(str(deposits["held"])) if deposits else 0
    returned = int(str(deposits["returned"])) if deposits else 0
    deducted = int(str(deposits["deducted"])) if deposits else 0
    return {
        "contracts_total": sum(by_status.values()), "by_status": by_status,
        "by_package": _counts(store, "package"),
        "billable_contracts": int(str(billable["n"])) if billable else 0,
        "monthly_base_cents": base, "monthly_extras_cents": extras_cents,
        "monthly_total_cents": base + extras_cents,
        "deposits_held_cents": held,
        "deposits_returnable_cents": held - returned - deducted,
        "notice_ending_30d": int(str(alerts["notice_soon"])) if alerts else 0,
        "pending_changes_due": int(str(alerts["pending_due"])) if alerts else 0,
    }
