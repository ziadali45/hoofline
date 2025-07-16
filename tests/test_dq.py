"""DQ checks detect planted issues and stay silent on clean data."""

from __future__ import annotations

import pytest

from conftest import make_owner
from hoofline.dq import get_issue, list_issues, run_dq, transition_issue
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store
from test_reports import META, STAMP, _invoice, _seed_boxes


def test_clean_data_is_silent(yard_store: Store) -> None:
    result = run_dq(yard_store, actor="joh", today="2026-01-15")
    assert result["total"] == 0 and result["created"] == 0


def _plant(store: Store) -> None:
    make_owner(store, email="sam@example.com")
    _seed_boxes(store)
    _invoice(store, "INV-AAAAAA", "2026-01-31", 10000)
    with store.transaction() as conn:
        conn.execute(f"INSERT INTO horse_owners (horse_id, owner_id, share_bp, is_primary,"
                     f" {META}) VALUES (1, 1, 5000, 1, ?, 'jo', ?, 'jo')",
                     (STAMP, STAMP))  # fmt: skip
        conn.execute(f"INSERT INTO stock_items (id, ref, name, kind, unit, reorder_level_x100,"
                     f" status, {META}) VALUES (1, 'STK-SEED1', 'Hay', 'hay', 'bale', 0,"
                     " 'active', ?, 'jo', ?, 'jo')", (STAMP, STAMP))  # fmt: skip
        conn.execute("INSERT INTO stock_movements (item_id, kind, qty_x100, unit_cost_cents,"
                     " at, actor) VALUES (1, 'issue', -100, 500, '2026-01-05T08:00:00Z', 'jo')"
                     )  # fmt: skip
        conn.execute("UPDATE invoices SET subtotal_cents = 9999, total_cents = 9999")
        conn.execute(f"INSERT INTO passports (horse_id, number, issuer, issued_on, expires_on,"
                     f" microchip, {META}) VALUES (1, 'P1', 'FEI', '2020-01-01', '2025-01-01',"
                     " '123456789012345', ?, 'jo', ?, 'jo')", (STAMP, STAMP))  # fmt: skip
        conn.execute(f"INSERT INTO contracts (ref, horse_id, owner_id, package, monthly_cents,"
                     f" starts_on, notice_days, status, {META}) VALUES ('CON-SEED1', 1, 1,"
                     " 'full', 50000, '2026-01-01', 30, 'active', ?, 'jo', ?, 'jo')",
                     (STAMP, STAMP))  # fmt: skip


def test_planted_issues_detected(yard_store: Store) -> None:
    _plant(yard_store)
    result = run_dq(yard_store, actor="joh", today="2026-01-15")
    findings = result["findings"]
    assert findings["shares_total"] == 1  # type: ignore[index]
    assert findings["negative_stock"] == 1  # type: ignore[index]
    assert findings["invoice_totals"] == 1  # type: ignore[index]
    assert findings["expired_passport"] == 1  # type: ignore[index]
    # Horse has an ended assignment only, so the contract lacks a box.
    assert findings["contract_without_box"] == 1  # type: ignore[index]
    assert result["created"] == result["total"] == 5
    again = run_dq(yard_store, actor="joh", today="2026-01-16")
    assert again["created"] == 0 and again["updated"] == 5
    assert list_issues(yard_store, page=Page(), status="open")["total"] == 5


def test_issue_lifecycle_and_reopen(yard_store: Store) -> None:
    _plant(yard_store)
    run_dq(yard_store, actor="joh", today="2026-01-15")
    issue = list_issues(yard_store, page=Page(), check_code="shares_total")["items"][0]  # type: ignore[index]
    ref = str(issue["ref"])
    with pytest.raises(ValidationError, match="note"):
        transition_issue(yard_store, actor="joh", ref=ref, target="resolved")
    acked = transition_issue(yard_store, actor="joh", ref=ref, target="acknowledged")
    assert acked["status"] == "acknowledged"
    resolved = transition_issue(yard_store, actor="joh", ref=ref, target="resolved",
                                note="shares fixed in source")  # fmt: skip
    assert resolved["resolved_by"] == "joh"
    with pytest.raises(ConflictError):
        transition_issue(yard_store, actor="joh", ref=ref, target="acknowledged")
    rerun = run_dq(yard_store, actor="joh", today="2026-01-17")
    assert rerun["reopened"] == 1
    assert get_issue(yard_store, ref)["status"] == "open"


def test_tamper_orphan_duplicate(yard_store: Store) -> None:
    _plant(yard_store)
    yard_store.conn.execute("PRAGMA foreign_keys = OFF")
    with yard_store.transaction() as conn:
        conn.execute("UPDATE audit_log SET detail_json = '{}' WHERE id = 1")
        conn.execute(f"INSERT INTO owner_notes (owner_id, body, pinned, {META})"
                     " VALUES (999, 'orphan', 0, ?, 'jo', ?, 'jo')", (STAMP, STAMP))  # fmt: skip
        conn.execute("DROP INDEX idx_owners_email")
        conn.execute(f"INSERT INTO owners (ref, kind, display_name, email, status, {META})"
                     " VALUES ('OWN-DUP001', 'person', 'Copy', 'sam@example.com', 'active',"
                     " ?, 'jo', ?, 'jo')", (STAMP, STAMP))  # fmt: skip
    result = run_dq(yard_store, actor="joh", today="2026-01-15")
    findings = result["findings"]
    assert findings["audit_chain"] == 1  # type: ignore[index]
    assert findings["orphan_reference"] >= 1  # type: ignore[index]
    assert findings["duplicate_identity"] == 1  # type: ignore[index]
