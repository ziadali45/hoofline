"""Data-quality checks (migration 83): detect, never auto-fix.
Each returns (entity_type, entity_id, detail, severity) findings;
:mod:`hoofline.dq` persists them. Silent on clean data."""

from __future__ import annotations

from hoofline.store import Store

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

