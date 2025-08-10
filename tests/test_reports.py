"""KPI arithmetic on seeded fixtures with known counts."""

from __future__ import annotations

from hoofline.reports import bucket_for, occupancy_report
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


def test_bucket_boundaries() -> None:
    assert [bucket_for(d) for d in (-5, 0, 30, 31, 60, 61, 90, 91)] == [
        "0-30", "0-30", "0-30", "31-60", "31-60", "61-90", "61-90", "90+",
    ]  # fmt: skip
