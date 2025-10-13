"""Data-quality checks (migration 83): detect, never auto-fix.
Each returns (entity_type, entity_id, detail, severity) findings;
:mod:`hoofline.dq` persists them. Silent on clean data."""

from __future__ import annotations

from hoofline.store import Store, first_broken_id
from hoofline.validation import parse_iso_date

Finding = tuple[str, str, str, str]


def check_orphans(store: Store) -> list[Finding]:
    rows = store.query("PRAGMA foreign_key_check")
    return [
        (
            "table",
            str(row["table"]),
            f"row {row['rowid']} references missing {row['parent']}",
            "high",
        )
        for row in rows
    ]


def check_shares(store: Store) -> list[Finding]:
    rows = store.query(
        "SELECT h.ref, SUM(ho.share_bp) AS total FROM horse_owners ho"
        " JOIN horses h ON h.id = ho.horse_id GROUP BY h.ref HAVING total != 10000"
    )
    return [
        ("horse", str(row["ref"]), f"ownership shares sum to {row['total']} bp, not 10000", "high")
        for row in rows
    ]


def check_negative_stock(store: Store) -> list[Finding]:
    rows = store.query(
        "SELECT i.ref, SUM(m.qty_x100) AS on_hand FROM stock_movements m"
        " JOIN stock_items i ON i.id = m.item_id GROUP BY i.ref HAVING on_hand < 0"
    )
    return [
        ("stock_item", str(row["ref"]), f"on-hand is {row['on_hand']} x100, below zero", "high")
        for row in rows
    ]


def check_invoice_totals(store: Store) -> list[Finding]:
    rows = store.query(
        "SELECT i.ref, i.subtotal_cents, i.tax_cents,"
        " COALESCE(SUM(l.amount_cents), 0) AS lines_amount,"
        " COALESCE(SUM(l.tax_cents), 0) AS lines_tax"
        " FROM invoices i LEFT JOIN invoice_lines l ON l.invoice_id = i.id"
        " GROUP BY i.ref HAVING i.subtotal_cents != lines_amount"
        " OR i.tax_cents != lines_tax"
    )
    return [
        ("invoice", str(row["ref"]),
         f"totals {row['subtotal_cents']}+{row['tax_cents']} cents != line sums"
         f" {row['lines_amount']}+{row['lines_tax']} cents", "high")
        for row in rows
    ]  # fmt: skip


def check_audit_chain(store: Store) -> list[Finding]:
    rows = store.query("SELECT * FROM audit_log ORDER BY id")
    broken = first_broken_id(rows)
    if broken is None:
        return []
    return [("audit_log", str(broken), f"hash chain breaks at entry {broken}", "high")]


def check_expired_passports(store: Store, today: str) -> list[Finding]:
    parse_iso_date(today, "today")
    rows = store.query(
        "SELECT h.ref, p.expires_on FROM passports p JOIN horses h ON h.id = p.horse_id"
        " WHERE h.status = 'resident' AND p.expires_on < ?",
        (today,),
    )
    return [
        ("horse", str(row["ref"]), f"passport expired {row['expires_on']}", "medium")
        for row in rows
    ]


def check_contract_without_box(store: Store) -> list[Finding]:
    """Active non-grass contracts need a live box assignment."""
    rows = store.query(
        "SELECT c.ref, c.package FROM contracts c"
        " WHERE c.status IN ('active', 'notice') AND c.package != 'grass'"
        " AND NOT EXISTS (SELECT 1 FROM box_assignments a"
        " WHERE a.horse_id = c.horse_id AND a.status = 'active')"
    )
    return [
        ("contract", str(row["ref"]),
         f"{row['package']} contract has no active box assignment", "medium")
        for row in rows
    ]  # fmt: skip


def check_duplicates(store: Store) -> list[Finding]:
    findings: list[Finding] = []
    specs = (
        ("horse", "SELECT microchip AS value, COUNT(*) AS n FROM passports"
                  " GROUP BY microchip HAVING n > 1", "microchip"),
        ("owner", "SELECT email AS value, COUNT(*) AS n FROM owners"
                  " WHERE email IS NOT NULL GROUP BY email HAVING n > 1", "email"),
    )  # fmt: skip
    for entity, sql, label in specs:
        for row in store.query(sql):
            findings.append(
                (entity, str(row["value"]), f"{label} appears {row['n']} times", "high")
            )
    return findings


def run_checks(store: Store, *, today: str) -> dict[str, list[Finding]]:
    """Every check by code; passport check is the only dated one."""
    return {
        "orphan_reference": check_orphans(store),
        "shares_total": check_shares(store),
        "negative_stock": check_negative_stock(store),
        "invoice_totals": check_invoice_totals(store),
        "audit_chain": check_audit_chain(store),
        "expired_passport": check_expired_passports(store, today),
        "contract_without_box": check_contract_without_box(store),
        "duplicate_identity": check_duplicates(store),
    }
