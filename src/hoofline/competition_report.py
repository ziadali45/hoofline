"""Competition metrics and health invariants (group 12).

Invariants services enforce (capacity, placing uniqueness, fee
snapshot agreement) are re-counted here so direct database edits
surface as a health error instead of silently drifting."""

from __future__ import annotations

from hoofline.competition_common import total
from hoofline.store import Store


def _sum(store: Store, sql: str) -> int:
    row = store.query_one(sql)
    return int(str(row["n"])) if row and row["n"] is not None else 0


def _by_status(store: Store, table: str) -> dict[str, int]:
    rows = store.query(f"SELECT status, COUNT(*) AS n FROM {table} GROUP BY status")
    return {str(row["status"]): int(str(row["n"])) for row in rows}


def competition_metrics(store: Store) -> dict[str, object]:
    """Aggregate competition counters for health/metrics reporting."""
    return {
        "competitions_total": total(store, "competitions"),
        "competitions_by_status": _by_status(store, "competitions"),
        "classes_total": total(store, "competition_classes"),
        "entries_total": total(store, "competition_entries"),
        "entries_by_status": _by_status(store, "competition_entries"),
        "results_total": total(store, "competition_results"),
        "fees_gross_cents": _sum(store, "SELECT SUM(amount_cents) AS n FROM entry_fees"),
        "fees_refund_cents": _sum(store, "SELECT SUM(refund_cents) AS n FROM entry_fees"),
        "fees_net_cents": _sum(
            store, "SELECT SUM(amount_cents - refund_cents) AS n FROM entry_fees"
        ),
        "fees_invoiced": total(store, "entry_fees WHERE invoice_id IS NOT NULL"),
        "prize_cents": _sum(store, "SELECT SUM(prize_cents) AS n FROM competition_results"),
        "over_capacity_classes": _sum(
            store,
            "SELECT COUNT(*) AS n FROM competition_classes c WHERE"
            " (SELECT COUNT(*) FROM competition_entries e WHERE e.class_id = c.id"
            "  AND e.status != 'withdrawn') > c.max_entries",
        ),
        "duplicate_placings": _sum(
            store,
            "SELECT COUNT(*) AS n FROM (SELECT class_id, placing FROM competition_results"
            " WHERE placing BETWEEN 1 AND 6 AND tied = 0"
            " GROUP BY class_id, placing HAVING COUNT(*) > 1)",
        ),
        "fee_mismatches": _sum(
            store,
            "SELECT COUNT(*) AS n FROM entry_fees f"
            " JOIN competition_entries e ON e.id = f.entry_id"
            " WHERE f.amount_cents != e.fee_cents OR f.owner_id != e.owner_id",
        ),
    }


def competition_tables_present(store: Store) -> bool:
    """True once migration 65 has created the competitions table."""
    row = store.query_one(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'competitions'"
    )
    return row is not None


def competition_health(store: Store) -> dict[str, object]:
    """Invariant status/detail for the top-level health report."""
    if not competition_tables_present(store):
        return {"status": "warn", "detail": "competitions table missing; run init"}
    metrics = competition_metrics(store)
    broken = sum(
        int(str(metrics[key]))
        for key in ("over_capacity_classes", "duplicate_placings", "fee_mismatches")
    )
    if broken:
        return {"status": "error", "detail": f"{broken} competition invariant violations"}
    return {
        "status": "ok",
        "detail": (
            f"{metrics['competitions_total']} competitions, "
            f"{metrics['entries_total']} entries, "
            f"net fees {metrics['fees_net_cents']} USD cents"
        ),
    }
