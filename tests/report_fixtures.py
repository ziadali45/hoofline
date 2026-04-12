"""Seed helpers for report analytics tests (direct rows, known totals)."""

from __future__ import annotations

from conftest import make_horse, make_owner, seed_refs
from hoofline.assignments import assign_box
from hoofline.boxes import add_box
from hoofline.store import Store

STAMP = "2027-01-01T00:00:00Z"
META = (STAMP, "seed", STAMP, "seed")
JAN = {"period_start": "2027-01-01", "period_end": "2027-02-01"}


def seed_boxes(store: Store) -> None:
    """Two North boxes, one South; horse 7 in N1 for 10 of 31 January days."""
    seed_refs(store, horses=(7, 8))
    north1 = add_box(store, actor="jo", barn="North", name="N1", size_m2_x10=144, kind="standard")
    add_box(store, actor="jo", barn="North", name="N2", size_m2_x10=144, kind="standard")
    south = add_box(store, actor="jo", barn="South", name="S1", size_m2_x10=200, kind="foaling")
    assign_box(
        store,
        actor="jo",
        box_id=int(str(north1["id"])),
        horse_id=7,
        from_date="2027-01-01",
        to_date="2027-01-11",
    )
    assign_box(store, actor="jo", box_id=int(str(south["id"])), horse_id=8, from_date="2026-12-15")


def seed_invoice(
    store: Store,
    owner_id: int,
    ref: str,
    *,
    issued: str,
    due: str,
    total: int,
    paid: int = 0,
    credited: int = 0,
    status: str = "issued",
) -> int:
    """One invoice whose single FULL line carries the whole total (no tax)."""
    with store.transaction() as conn:
        cursor = conn.execute(
            "INSERT INTO invoices (ref, owner_id, kind, period_start, period_end,"
            " issued_on, due_on, terms_days, status, subtotal_cents, tax_cents,"
            " total_cents, paid_cents, credited_cents, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, ?, 'manual', '2027-01-01',"
            " '2027-02-01', ?, ?, 14, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)",
            (ref, owner_id, issued, due, status, total, total, paid, credited, *META),
        )
        invoice_id = int(cursor.lastrowid or 0)
        conn.execute(
            "INSERT INTO invoice_lines (invoice_id, code, description, qty_x100,"
            " unit_cents, tax_bp, amount_cents, tax_cents, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, 'FULL', 'Full livery', 100, ?,"
            " 0, ?, 0, ?, ?, ?, ?)",
            (invoice_id, total, total, *META),
        )
    return invoice_id


def seed_owner_horse(store: Store) -> tuple[int, int]:
    owner = make_owner(store)
    horse = make_horse(store)
    return int(str(owner["id"])), int(str(horse["id"]))
