"""KPI arithmetic on seeded fixtures with known counts."""

from __future__ import annotations

from conftest import make_owner
from hoofline.reports import arrears_report, bucket_for, occupancy_report, revenue_report
from hoofline.store import Store

STAMP = "2026-01-01T00:00:00Z"
META = "created_at, created_by, updated_at, updated_by"


def _seed_boxes(store: Store) -> None:
    with store.transaction() as conn:
        for name, status in (("A1", "available"), ("A2", "available"), ("Old", "retired")):
            conn.execute(
                f"INSERT INTO boxes (ref, barn, name, size_m2_x10, kind, status, {META})"
                " VALUES (?, 'Main', ?, 120, 'standard', ?, ?, 'jo', ?, 'jo')",
                (f"BOX-{name}", name, status, STAMP, STAMP),
            )
        conn.execute(
            f"INSERT INTO horses (id, ref, name, breed, sex, birth_date, colour,"
            f" height_cm, status, {META}) VALUES (1, 'HRS-SEED1', 'Amber', 'Arabian',"
            " 'mare', '2020-05-01', 'bay', 152, 'resident', ?, 'jo', ?, 'jo')",
            (STAMP, STAMP),
        )
        conn.execute(
            f"INSERT INTO box_assignments (box_id, horse_id, from_date, to_date, status, {META})"
            " VALUES (1, 1, '2026-01-01', '2026-01-11', 'ended', ?, 'jo', ?, 'jo')",
            (STAMP, STAMP),
        )


def test_occupancy_box_days(yard_store: Store) -> None:
    _seed_boxes(yard_store)
    report = occupancy_report(yard_store, start="2026-01-01", end="2026-01-10")
    # 2 live boxes x 10 days; one assignment covers all 10 days.
    assert (report["numerator"], report["denominator"]) == (10, 20)
    assert report["value_bp"] == 5000


def test_empty_occupancy_has_no_percent(yard_store: Store) -> None:
    report = occupancy_report(yard_store, start="2026-01-01", end="2026-01-31")
    assert report["denominator"] == 0 and report["value_bp"] is None


def _invoice(store: Store, ref: str, due: str, total: int, paid: int = 0) -> None:
    with store.transaction() as conn:
        conn.execute(
            f"INSERT INTO invoices (ref, owner_id, kind, period_start, period_end,"
            f" issued_on, due_on, status, subtotal_cents, tax_cents, total_cents,"
            f" paid_cents, {META}) VALUES (?, 1, 'manual', '2026-01-01', '2026-01-31',"
            " '2026-01-01', ?, 'issued', ?, 0, ?, ?, ?, 'jo', ?, 'jo')",
            (ref, due, total, total, paid, STAMP, STAMP),
        )
        conn.execute(
            f"INSERT INTO invoice_lines (invoice_id, code, description, qty_x100,"
            f" unit_cents, tax_bp, amount_cents, tax_cents, {META})"
            " SELECT id, 'LIVERY', 'Livery', 100, ?, 0, ?, 0, ?, 'jo', ?, 'jo'"
            " FROM invoices WHERE ref = ?",
            (total, total, STAMP, STAMP, ref),
        )


def test_revenue_and_arrears(yard_store: Store) -> None:
    make_owner(yard_store)
    _invoice(yard_store, "INV-AAAAAA", "2026-01-31", 10000, paid=4000)
    _invoice(yard_store, "INV-BBBBBB", "2025-10-01", 5000)
    revenue = revenue_report(yard_store, start="2026-01-01", end="2026-01-31")
    assert revenue["revenue_cents"] == 15000
    assert revenue["rows"][0]["package"] == "other"  # type: ignore[index]
    arrears = arrears_report(yard_store, today="2026-02-15")
    assert arrears["total_balance_cents"] == 11000
    assert arrears["buckets"]["0-30"]["balance_cents"] == 6000  # type: ignore[index]
    assert arrears["buckets"]["90+"]["balance_cents"] == 5000  # type: ignore[index]
    assert arrears["value_bp"] == 10000


def test_bucket_boundaries() -> None:
    assert [bucket_for(d) for d in (-5, 0, 30, 31, 60, 61, 90, 91)] == [
        "0-30", "0-30", "0-30", "31-60", "31-60", "61-90", "61-90", "90+",
    ]  # fmt: skip
