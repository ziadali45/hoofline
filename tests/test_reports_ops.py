"""Lesson/health KPIs and snapshot round-trip."""

from __future__ import annotations

from conftest import make_owner
from hoofline.records import Page
from hoofline.report_snapshots import get_snapshot, list_snapshots, save_snapshot
from hoofline.reports_ops import feed_cost_report, health_report_kpi, lessons_report, staff_report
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


def test_snapshot_round_trip(yard_store: Store) -> None:
    payload = lessons_report(yard_store, start="2026-01-01", end="2026-01-31")
    saved = save_snapshot(yard_store, actor="joh", payload=payload,
                          start="2026-01-01", end="2026-01-31")  # fmt: skip
    assert str(saved["ref"]).startswith("RPT-")
    assert get_snapshot(yard_store, str(saved["ref"]))["payload"]["kind"] == "lessons"  # type: ignore[index]
    assert list_snapshots(yard_store, page=Page(), kind="lessons")["total"] == 1


def test_feed_cost_and_staff(yard_store: Store) -> None:
    make_owner(yard_store)
    _seed_boxes(yard_store)
    with yard_store.transaction() as conn:
        conn.execute(f"INSERT INTO contracts (ref, horse_id, owner_id, package, monthly_cents,"
                     f" starts_on, notice_days, status, {META}) VALUES ('CON-SEED1', 1, 1,"
                     " 'full', 50000, '2026-01-01', 30, 'active', ?, 'jo', ?, 'jo')",
                     (STAMP, STAMP))  # fmt: skip
        conn.execute(f"INSERT INTO stock_items (id, ref, name, kind, unit, reorder_level_x100,"
                     f" status, {META}) VALUES (1, 'STK-SEED1', 'Hay', 'hay', 'bale', 0,"
                     " 'active', ?, 'jo', ?, 'jo')", (STAMP, STAMP))  # fmt: skip
        conn.execute("INSERT INTO stock_movements (item_id, kind, qty_x100, unit_cost_cents,"
                     " at, actor) VALUES (1, 'issue', -1000, 500, '2026-01-05T08:00:00Z', 'jo')"
                     )  # fmt: skip
        conn.execute(f"INSERT INTO staff (id, ref, name, role, hourly_cents,"
                     f" max_hours_week_x100, status, {META}) VALUES (1, 'STF-SEED1', 'Jo',"
                     " 'groom', 1800, 3750, 'active', ?, 'jo', ?, 'jo')",
                     (STAMP, STAMP))  # fmt: skip
        conn.execute(f"INSERT INTO shifts (id, code, name, starts_time, ends_time, break_min,"
                     f" overnight, status, {META}) VALUES (1, 'EARLY', 'Early', '06:00',"
                     " '14:00', 30, 0, 'active', ?, 'jo', ?, 'jo')", (STAMP, STAMP))  # fmt: skip
        conn.execute(f"INSERT INTO rota_assignments (ref, staff_id, shift_id, date, starts_at,"
                     f" ends_at, minutes, break_min, hourly_cents, status, overtime,"
                     f" overtime_reason, {META})"
                     " VALUES ('ROT-SEED1', 1, 1, '2026-01-05', '2026-01-05T06:00:00Z',"
                     " '2026-01-05T14:00:00Z', 450, 30, 1800, 'worked', 1, 'cover',"
                     " ?, 'jo', ?, 'jo')",
                     (STAMP, STAMP))  # fmt: skip
    feed = feed_cost_report(yard_store, start="2026-01-01", end="2026-01-10")
    assert (feed["issue_value_cents"], feed["horse_days"]) == (5000, 10)
    assert feed["cents_per_horse_day"] == 500
    staff = staff_report(yard_store, start="2026-01-01", end="2026-01-31")
    assert (staff["total_minutes"], staff["overtime_minutes"]) == (450, 450)
    assert staff["weeks"][0]["week"] == "2026-W02"  # type: ignore[index]
