"""Feed cost, health compliance, staff hours, and summary analytics."""

from conftest import make_horse
from hoofline.report_compute import compute
from hoofline.report_ops import feed_cost, health_compliance, staff_hours
from hoofline.store import Store
from report_fixtures import JAN, META


def _seed_ops(store: Store) -> tuple[int, int]:
    first = int(str(make_horse(store, "Amber")["id"]))
    second = int(str(make_horse(store, "Bracken")["id"]))
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO stock_items (id, ref, name, kind, unit,"
            " reorder_level_x100, created_at, created_by, updated_at, updated_by)"
            " VALUES (1, 'STK-HAY', 'Hay', 'hay', 'kg', 0, ?, ?, ?, ?)",
            META,
        )
        for qty, cost, at in (
            (-1000, 200, "2027-01-05T08:00:00Z"),
            (-500, 300, "2027-01-06T08:00:00Z"),
            (-900, 300, "2027-02-06T08:00:00Z"),
        ):
            conn.execute(
                "INSERT INTO stock_movements (item_id, kind, qty_x100,"
                " unit_cost_cents, at, actor) VALUES (1, 'issue', ?, ?, ?, 'jo')",
                (qty, cost, at),
            )
        for table, label, horse, due in (
            ("vaccination_programmes", "vaccine", first, "2027-06-01"),
            ("worming_programmes", "product", first, "2027-06-01"),
            ("vaccination_programmes", "vaccine", second, "2027-06-01"),
            ("worming_programmes", "product", second, "2026-12-01"),
        ):
            conn.execute(
                f"INSERT INTO {table} (horse_id, {label}, interval_days,"
                " next_due_on, created_at, created_by, updated_at, updated_by)"
                " VALUES (?, 'X', 180, ?, ?, ?, ?, ?)",
                (horse, due, *META),
            )
    return first, second


def test_feed_cost_and_health_compliance(yard_store: Store) -> None:
    _seed_ops(yard_store)
    feed = feed_cost(yard_store, **JAN)
    assert feed["total_cents"] == 3500
    kpis = feed["kpis"]
    assert isinstance(kpis, list)
    assert (kpis[0]["numerator"], kpis[0]["denominator"], kpis[0]["value_cents"]) == (3500, 62, 56)
    health = health_compliance(yard_store, **JAN, as_of="2027-01-15")
    health_kpis = health["kpis"]
    assert isinstance(health_kpis, list)
    assert (
        health_kpis[0]["numerator"],
        health_kpis[0]["denominator"],
        health_kpis[0]["value_bp"],
    ) == (1, 2, 5000)


def test_staff_hours_and_summary_bundle(yard_store: Store) -> None:
    _seed_ops(yard_store)
    with yard_store.transaction() as conn:
        conn.execute(
            "INSERT INTO staff (id, ref, name, role, hourly_cents,"
            " max_hours_week_x100, created_at, created_by, updated_at, updated_by)"
            " VALUES (1, 'STF-JO', 'Jo Hart', 'groom', 1800, 3750, ?, ?, ?, ?)",
            META,
        )
        conn.execute(
            "INSERT INTO shifts (id, code, name, starts_time, ends_time, break_min,"
            " overnight, created_at, created_by, updated_at, updated_by)"
            " VALUES (1, 'EARLY', 'Early', '06:00', '14:00', 30, 0, ?, ?, ?, ?)",
            META,
        )
        conn.execute(
            "INSERT INTO rota_assignments (id, ref, staff_id, shift_id, date,"
            " starts_at, ends_at, minutes, break_min, hourly_cents, status, overtime,"
            " overtime_reason, created_at, created_by, updated_at, updated_by)"
            " VALUES (1, 'ROT-1', 1, 1, '2027-01-05', '2027-01-05T06:00:00Z',"
            " '2027-01-05T14:00:00Z', 450, 30, 1800, 'worked', 1, 'show',"
            " ?, ?, ?, ?)",
            META,
        )
        conn.execute(
            "INSERT INTO time_entries (assignment_id, clock_in, clock_out, status,"
            " approved_minutes, approved_by, approved_at, hourly_cents, created_at,"
            " created_by, updated_at, updated_by) VALUES (1,"
            " '2027-01-05T06:00:00Z', '2027-01-05T14:00:00Z', 'approved', 450, 'mgr',"
            " '2027-01-05T15:00:00Z', 1800, ?, ?, ?, ?)",
            META,
        )
    staff = staff_hours(yard_store, **JAN)
    assert staff["total_cents"] == 13500
    summary = compute(yard_store, kind="summary", **JAN, as_of="2027-01-15")
    rows = summary["rows"]
    assert isinstance(rows, list) and len(rows) == 7
    assert [r["group_key"] for r in rows] == [
        "occupancy",
        "revenue",
        "ageing",
        "lessons",
        "feed_cost",
        "health",
        "staff",
    ]
