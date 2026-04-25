"""Migrations: order, idempotence, checksum drift, foundation tables."""

from pathlib import Path

import pytest

from hoofline.errors import StorageError
from hoofline.schema import MIGRATIONS, SCHEMA_VERSION, apply_migrations, current_version
from hoofline.store import Store

VERSIONS = [migration.version for migration in MIGRATIONS]


def test_apply_creates_foundation_tables(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        assert current_version(store) == 0
        assert apply_migrations(store) == VERSIONS
        assert current_version(store) == VERSIONS[-1] == SCHEMA_VERSION == 124
        assert {75, 76, 77, 78, 79} <= set(VERSIONS)
        assert [v for v in VERSIONS if 90 <= v <= 94] == [90, 91, 92, 93, 94]
        assert [v for v in VERSIONS if 95 <= v <= 99] == [95, 96, 97, 98, 99]
        assert {100, 101, 102, 103, 104} <= set(VERSIONS)
        assert [v for v in VERSIONS if 105 <= v <= 109] == [105, 106, 107, 108, 109]
        assert [v for v in VERSIONS if 110 <= v <= 114] == [110, 111, 112, 113, 114]
        assert [v for v in VERSIONS if 115 <= v <= 119] == [115, 116, 117, 118, 119]
        assert [v for v in VERSIONS if 120 <= v <= 124] == [120, 121, 122, 123, 124]
        tables = {
            r["name"] for r in store.query("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {
            "users",
            "audit_log",
            "settings",
            "schema_migrations",
            "owners",
            "owner_contacts",
            "owner_addresses",
            "emergency_contacts",
            "owner_notes",
            "horses",
            "horse_owners",
            "passports",
            "horse_measurements",
            "horse_notes",
            "horse_flags",
            "boxes",
            "paddocks",
            "box_assignments",
            "turnout_groups",
            "turnout_group_members",
            "turnout_sessions",
            "turnout_session_horses",
            "stock_items",
            "stock_movements",
            "feed_plans",
            "feed_plan_items",
            "stock_counts",
            "price_list",
            "invoices",
            "invoice_lines",
            "payments",
            "credit_notes",
            "credit_allocations",
            "professionals",
            "visits",
            "health_events",
            "vaccination_programmes",
            "vaccination_records",
            "worming_programmes",
            "worming_records",
            "instructors",
            "lesson_types",
            "lessons",
            "lesson_riders",
            "lesson_packages",
            "arenas",
            "arena_bookings",
            "lesson_arena",
            "arena_blocks",
            "booking_series",
            "arena_rates",
            "staff",
            "shifts",
            "rota_assignments",
            "time_entries",
            "leave_requests",
            "vehicles",
            "transport_bookings",
            "hire_boxes",
            "journey_legs",
            "transport_charges",
            "tack_items",
            "tack_assignments",
            "tack_maintenance",
            "tack_checks",
            "tack_loans",
            "notification_rules",
            "notifications",
            "notification_deliveries",
            "reminder_schedules",
            "digests",
            "portal_tokens",
            "portal_token_scopes",
            "portal_requests",
            "portal_request_events",
            "portal_access_log",
            "export_bundles",
            "export_bundle_sections",
            "import_runs",
            "backup_records",
            "search_index_entries",
            "facility_assets",
            "facility_contractors",
            "facility_work_orders",
            "facility_inspections",
            "facility_costs",
            "breeding_profiles",
            "coverings",
            "pregnancy_checks",
            "foalings",
            "foal_registrations",
            "insurance_policies",
            "insurance_coverage",
            "insurance_claims",
            "insurance_payouts",
            "insurance_renewals",
        } <= tables
        assert [v for v in VERSIONS if 50 <= v <= 54] == [50, 51, 52, 53, 54]


def test_apply_is_idempotent(yard_store: Store) -> None:
    assert apply_migrations(yard_store) == []
    rows = yard_store.query("SELECT version FROM schema_migrations ORDER BY version")
    assert [row["version"] for row in rows] == VERSIONS


@pytest.mark.parametrize(
    ("sql", "params", "match"),
    [
        ("UPDATE schema_migrations SET checksum=? WHERE version=?", ("0" * 64, 1), "drift"),
        ("INSERT INTO schema_migrations VALUES (?,?,?,?)", (999, "future", "x", "t"), "unknown"),
    ],
)
def test_registry_tampering_rejected(
    yard_store: Store, sql: str, params: tuple[object, ...], match: str
) -> None:
    with yard_store.transaction() as conn:
        conn.execute(sql, params)
    with pytest.raises(StorageError, match=match):
        apply_migrations(yard_store)


def test_registry_versions_ascending_and_unique() -> None:
    versions = [migration.version for migration in MIGRATIONS]
    assert versions == sorted(set(versions))
    assert all(len(migration.checksum) == 64 for migration in MIGRATIONS)
