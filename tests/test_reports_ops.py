"""Lesson/health KPIs and snapshot round-trip."""

from __future__ import annotations

from hoofline.reports_ops import health_report_kpi, lessons_report
from hoofline.store import Store
from test_reports import META, STAMP, _seed_boxes


def _seed_lessons(store: Store) -> None:
    with store.transaction() as conn:
        conn.execute(f"INSERT INTO instructors (id, ref, name, hourly_cents, {META})"
                     " VALUES (1, 'INS-SEED1', 'Pat', 4500, ?, 'jo', ?, 'jo')",
                     (STAMP, STAMP))  # fmt: skip
        conn.execute(f"INSERT INTO lesson_types (id, code, name, duration_min, price_cents,"
                     f" max_riders, tax_bp, {META}) VALUES (1, 'PRIVATE', 'Private', 60,"
                     " 6000, 2, 1000, ?, 'jo', ?, 'jo')", (STAMP, STAMP))  # fmt: skip
        lessons = (("LES-AAAAAA", "completed"), ("LES-BBBBBB", "no_show"),
                   ("LES-CCCCCC", "cancelled"))  # fmt: skip
        for ref, status in lessons:
            conn.execute(
                f"INSERT INTO lessons (ref, type_id, instructor_id, starts_at, ends_at,"
                f" duration_min, status, price_cents, tax_bp, tax_cents,"
                f" instructor_hourly_cents, credit_state, {META}) VALUES"
                " (?, 1, 1, '2026-01-10T10:00:00Z', '2026-01-10T11:00:00Z', 60,"
                " ?, 6000, 1000, 600, 4500, 'none', ?, 'jo', ?, 'jo')",
                (ref, status, STAMP, STAMP),
            )


def test_lesson_utilization(yard_store: Store) -> None:
    _seed_lessons(yard_store)
    report = lessons_report(yard_store, start="2026-01-01", end="2026-01-31")
    assert (report["numerator"], report["denominator"], report["value_bp"]) == (1, 2, 5000)


def test_health_compliance(yard_store: Store) -> None:
    _seed_boxes(yard_store)  # one resident horse
    empty = health_report_kpi(yard_store, today="2026-01-15")
    assert (empty["numerator"], empty["denominator"]) == (0, 1)
    with yard_store.transaction() as conn:
        programmes = (("vaccination_programmes", "vaccine"),
                      ("worming_programmes", "product"))  # fmt: skip
        for table, label in programmes:
            conn.execute(
                f"INSERT INTO {table} (horse_id, {label}, interval_days, last_on,"
                f" next_due_on, status, {META}) VALUES (1, 'X', 365, '2026-01-01',"
                " '2027-01-01', 'active', ?, 'jo', ?, 'jo')",
                (STAMP, STAMP),
            )
    report = health_report_kpi(yard_store, today="2026-01-15")
    assert report["value_bp"] == 10000 and report["current_horses"] == ["HRS-SEED1"]
