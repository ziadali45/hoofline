"""Ageing bucket boundaries and lesson utilization analytics."""

from conftest import lesson_setup
from hoofline import lesson
from hoofline.report_ageing import ageing, bucket_for
from hoofline.report_analytics import lessons
from hoofline.store import Store
from report_fixtures import JAN, seed_invoice, seed_owner_horse


def test_bucket_boundaries() -> None:
    assert [bucket_for(d) for d in (-1, 0, 30, 31, 60, 61, 90, 91)] == [
        "not_due",
        "days_0_30",
        "days_0_30",
        "days_31_60",
        "days_31_60",
        "days_61_90",
        "days_61_90",
        "days_90_plus",
    ]


def test_ageing_buckets_balances_and_entries(yard_store: Store) -> None:
    owner_id, _ = seed_owner_horse(yard_store)
    seed_invoice(yard_store, owner_id, "INV-A", issued="2027-02-20", due="2027-03-05", total=10000)
    seed_invoice(
        yard_store,
        owner_id,
        "INV-B",
        issued="2027-01-15",
        due="2027-01-29",
        total=20000,
        paid=5000,
        status="part_paid",
    )
    seed_invoice(
        yard_store,
        owner_id,
        "INV-C",
        issued="2026-11-01",
        due="2026-11-15",
        total=30000,
        status="overdue",
    )
    seed_invoice(
        yard_store,
        owner_id,
        "INV-D",
        issued="2027-01-01",
        due="2027-01-15",
        total=40000,
        paid=40000,
        status="paid",
    )
    result = ageing(yard_store, **JAN, as_of="2027-03-01")
    rows = result["rows"]
    assert isinstance(rows, list)
    by_bucket = {str(r["group_key"]): r["amount_cents"] for r in rows}  # all buckets present
    assert by_bucket == {
        "not_due": 10000,
        "days_0_30": 0,
        "days_31_60": 15000,
        "days_61_90": 0,
        "days_90_plus": 30000,
    }
    assert result["total_cents"] == 55000  # paid invoice excluded
    entries, kpis = result["entries"], result["kpis"]
    assert isinstance(entries, list) and len(entries) == 3
    assert isinstance(kpis, list)
    assert (kpis[1]["numerator"], kpis[1]["denominator"]) == (45000, 55000)


def test_lesson_utilization_completed_over_settled(yard_store: Store) -> None:
    setup, refs = lesson_setup(yard_store), []
    for day in ("10", "11", "12", "13"):
        booked = lesson.book_lesson(
            yard_store,
            actor="jo",
            type_code=setup["type"],
            instructor_ref=setup["instructor"],
            starts_at=f"2027-01-{day}T10:00:00Z",
            riders=[(setup["owner"], "Sam Reed", setup["horse"])],
        )
        refs.append(str(booked["ref"]))
    for ref in refs[:2]:
        lesson.complete_lesson(yard_store, actor="jo", ref=ref)
    lesson.cancel_lesson(yard_store, actor="jo", ref=refs[2], reason="rain")
    result = lessons(yard_store, **JAN)
    kpis = result["kpis"]
    assert isinstance(kpis, list)
    assert (kpis[0]["numerator"], kpis[0]["denominator"], kpis[0]["value_bp"]) == (2, 3, 6667)
    assert result["total_cents"] == 12000
