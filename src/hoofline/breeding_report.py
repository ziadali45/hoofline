"""Breeding reports: due list, season summary, metrics, health.

Due is always against an explicit ``today``: mares confirmed in
foal whose expected foaling falls inside the window (overdue
first), pregnancy rechecks coming due, and booked coverings
still to happen (stale bookings included). Season figures pin
numerator and denominator beside every basis-point rate. Money
is integer USD cents. See ``docs/breeding.md``.
"""

from __future__ import annotations

from hoofline.breeding_common import add_days, days_between
from hoofline.records import counts_by_status, invariant_health, missing_health, total
from hoofline.records import scalar_int as _sum
from hoofline.records import table_present as _table_present
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_int

# Latest check per covering: no newer check for the same covering.
_LATEST = (
    "NOT EXISTS (SELECT 1 FROM pregnancy_checks newer"
    " WHERE newer.covering_id = p.covering_id"
    " AND (newer.checked_on > p.checked_on"
    " OR (newer.checked_on = p.checked_on AND newer.id > p.id)))"
)
_NO_FOALING = "NOT EXISTS (SELECT 1 FROM foalings f WHERE f.covering_id = p.covering_id)"


def _due_rows(
    store: Store, sql: str, params: tuple[object, ...], today: str, date_key: str
) -> list[dict[str, object]]:
    """Due rows annotated with signed days from ``today``."""
    rows = []
    for row in store.query(sql, params):
        item = dict(row)
        item["days_until"] = days_between(today, str(item[date_key]))
        item["overdue"] = str(item[date_key]) < today
        rows.append(item)
    return rows


def due_report(store: Store, *, today: str, window_days: int = 30) -> dict[str, object]:
    """Expected foalings, rechecks, and bookings due by horizon."""
    day = parse_iso_date(today, "today")
    window = require_int(window_days, "window_days", minimum=0, maximum=365)
    horizon = add_days(day, window)
    foalings = _due_rows(
        store,
        "SELECT p.ref AS check_ref, c.ref AS covering_ref,"
        " m.ref AS mare_ref, m.name AS mare_name,"
        " s.ref AS stallion_ref, p.expected_foaling_on"
        " FROM pregnancy_checks p"
        " JOIN coverings c ON c.id = p.covering_id"
        " JOIN horses m ON m.id = p.mare_id"
        " JOIN horses s ON s.id = c.stallion_id"
        f" WHERE p.result = 'in_foal' AND {_LATEST} AND {_NO_FOALING}"
        " AND p.expected_foaling_on <= ?"
        " ORDER BY p.expected_foaling_on, m.name",
        (horizon,),
        day,
        "expected_foaling_on",
    )
    checks = _due_rows(
        store,
        "SELECT p.ref AS check_ref, c.ref AS covering_ref,"
        " m.ref AS mare_ref, m.name AS mare_name, p.result,"
        " p.next_check_on FROM pregnancy_checks p"
        " JOIN coverings c ON c.id = p.covering_id"
        " JOIN horses m ON m.id = p.mare_id"
        f" WHERE p.next_check_on IS NOT NULL AND {_LATEST} AND {_NO_FOALING}"
        " AND p.result IN ('in_foal', 'inconclusive')"
        " AND p.next_check_on <= ? ORDER BY p.next_check_on, m.name",
        (horizon,),
        day,
        "next_check_on",
    )
    bookings = _due_rows(
        store,
        "SELECT c.ref AS covering_ref, m.ref AS mare_ref,"
        " m.name AS mare_name, s.ref AS stallion_ref,"
        " s.name AS stallion_name, c.method, c.covering_on, c.fee_cents"
        " FROM coverings c JOIN horses m ON m.id = c.mare_id"
        " JOIN horses s ON s.id = c.stallion_id"
        " WHERE c.status = 'booked' AND c.covering_on <= ?"
        " ORDER BY c.covering_on, m.name",
        (horizon,),
        day,
        "covering_on",
    )
    return {
        "today": day,
        "window_days": window,
        "horizon": horizon,
        "expected_foalings": foalings,
        "expected_foaling_count": len(foalings),
        "checks_due": checks,
        "checks_due_count": len(checks),
        "booked_coverings": bookings,
        "booked_covering_count": len(bookings),
    }


def season_report(store: Store, *, year: int) -> dict[str, object]:
    """One calendar year's breeding figures, rates with raw counts.

    Conception counts completed coverings of the year that ever
    checked ``in_foal`` over those with any check; zero checked
    yields a null rate, never a fabricated zero.
    """
    clean_year = require_int(year, "year", minimum=2000, maximum=2100)
    prefix = f"{clean_year:04d}"
    in_year = "substr(covering_on, 1, 4) = ?"
    checked = _conception_count(store, prefix, "")
    conceived = _conception_count(store, prefix, " AND p.result = 'in_foal'")
    stallions = [
        {
            "stallion_ref": row["ref"],
            "stallion_name": row["name"],
            "completed_coverings": int(str(row["n"])),
            "fees_cents": int(str(row["fees"])),
        }
        for row in store.query(
            "SELECT s.ref, s.name, COUNT(*) AS n, SUM(c.fee_cents) AS fees"
            " FROM coverings c JOIN horses s ON s.id = c.stallion_id"
            " WHERE c.status = 'completed' AND substr(c.covering_on, 1, 4) = ?"
            " GROUP BY s.id ORDER BY fees DESC, s.ref",
            (prefix,),
        )
    ]
    return {
        "year": clean_year,
        "coverings_by_status": _grouped(store, "coverings", "status", in_year, prefix),
        "coverings_by_method": _grouped(store, "coverings", "method", in_year, prefix),
        "completed_fees_cents": _sum(
            store,
            f"SELECT SUM(fee_cents) AS n FROM coverings WHERE status = 'completed' AND {in_year}",
            (prefix,),
        ),
        "conception": {
            "numerator": conceived,
            "denominator": checked,
            "basis_points": conceived * 10000 // checked if checked else None,
        },
        "foalings_by_outcome": _grouped(
            store, "foalings", "outcome", "substr(foaled_on, 1, 4) = ?", prefix
        ),
        "live_foals": _sum(
            store,
            "SELECT SUM(CASE outcome WHEN 'live' THEN foal_count"
            " WHEN 'mixed' THEN 1 ELSE 0 END) AS n FROM foalings"
            " WHERE substr(foaled_on, 1, 4) = ?",
            (prefix,),
        ),
        "registrations_by_status": _grouped(
            store, "foal_registrations", "status", "substr(created_at, 1, 4) = ?", prefix
        ),
        "by_stallion": stallions,
    }


def _grouped(store: Store, table: str, column: str, where: str, prefix: str) -> dict[str, int]:
    """``{value: count}`` for one year-filtered table/column."""
    return {
        str(row["v"]): int(str(row["n"]))
        for row in store.query(
            f"SELECT {column} AS v, COUNT(*) AS n FROM {table}"
            f" WHERE {where} GROUP BY {column} ORDER BY {column}",
            (prefix,),
        )
    }


def _conception_count(store: Store, prefix: str, extra: str) -> int:
    """Distinct completed coverings of the year with a check."""
    return _sum(store, "SELECT COUNT(DISTINCT c.id) AS n FROM coverings c"
                " JOIN pregnancy_checks p ON p.covering_id = c.id" + extra
                + " WHERE c.status = 'completed'"
                " AND substr(c.covering_on, 1, 4) = ?", (prefix,))


def breeding_tables_present(store: Store) -> bool:
    return _table_present(store, "breeding_profiles")


def breeding_metrics(store: Store) -> dict[str, object]:
    """Aggregate counters, including invariant violation counts."""
    return {
        "profiles_total": total(store, "breeding_profiles"),
        "profiles_by_status": counts_by_status(store, "breeding_profiles"),
        "profiles_by_role": counts_by_status(store, "breeding_profiles",
                                             column="role"),
        "coverings_total": total(store, "coverings"),
        "coverings_by_status": counts_by_status(store, "coverings"),
        "coverings_by_method": counts_by_status(store, "coverings",
                                                column="method"),
        "completed_fees_cents": _sum(
            store, "SELECT SUM(fee_cents) AS n FROM coverings"
            " WHERE status = 'completed'"),
        "checks_total": total(store, "pregnancy_checks"),
        "checks_by_result": counts_by_status(store, "pregnancy_checks",
                                             column="result"),
        "mares_in_foal": _sum(
            store, "SELECT COUNT(*) AS n FROM pregnancy_checks p"
            f" WHERE p.result = 'in_foal' AND {_LATEST} AND {_NO_FOALING}"),
        "foalings_total": total(store, "foalings"),
        "foalings_by_outcome": counts_by_status(store, "foalings",
                                                column="outcome"),
        "live_foals": _sum(
            store, "SELECT SUM(CASE outcome WHEN 'live' THEN foal_count"
            " WHEN 'mixed' THEN 1 ELSE 0 END) AS n FROM foalings"),
        "registrations_total": total(store, "foal_registrations"),
        "registrations_by_status": counts_by_status(store, "foal_registrations"),
        "registration_fees_cents": _sum(
            store, "SELECT SUM(fee_cents) AS n FROM foal_registrations"
            " WHERE status IN ('pending', 'registered')"),
        **{name: _sum(store, sql) for name, sql in _INVARIANT_SQL.items()},
    }


_COUNT = "SELECT COUNT(*) AS n FROM "
_INVARIANT_SQL = {
    "profile_role_mismatch": _COUNT + "breeding_profiles p"
    " JOIN horses h ON h.id = p.horse_id WHERE p.role != h.sex",
    "booked_without_active_profile": _COUNT + "coverings c"
    " WHERE c.status = 'booked' AND (NOT EXISTS (SELECT 1"
    " FROM breeding_profiles p WHERE p.horse_id = c.mare_id"
    " AND p.role = 'mare' AND p.status = 'active') OR NOT EXISTS"
    " (SELECT 1 FROM breeding_profiles p WHERE p.horse_id = c.stallion_id"
    " AND p.role = 'stallion' AND p.status = 'active'))",
    "double_booked_mare": _COUNT + "(SELECT mare_id FROM coverings"
    " WHERE status = 'booked' GROUP BY mare_id HAVING COUNT(*) > 1)",
    "check_mare_mismatch": _COUNT + "pregnancy_checks p"
    " JOIN coverings c ON c.id = p.covering_id WHERE p.mare_id != c.mare_id",
    "check_on_uncompleted": _COUNT + "pregnancy_checks p"
    " JOIN coverings c ON c.id = p.covering_id WHERE c.status != 'completed'",
    "foaling_mare_mismatch": _COUNT + "foalings f"
    " JOIN coverings c ON c.id = f.covering_id WHERE f.mare_id != c.mare_id",
    "registration_dam_mismatch": _COUNT + "foal_registrations r"
    " JOIN foalings f ON f.id = r.foaling_id WHERE r.dam_id != f.mare_id",
    "registration_over_capacity": _COUNT + "foalings f WHERE"
    " (SELECT COUNT(*) FROM foal_registrations r WHERE r.foaling_id = f.id"
    " AND r.status IN ('pending', 'registered')) >"
    " CASE f.outcome WHEN 'live' THEN f.foal_count"
    " WHEN 'mixed' THEN 1 ELSE 0 END",
}
_INVARIANTS = tuple(_INVARIANT_SQL)


def breeding_health(store: Store, *, today: str) -> dict[str, object]:
    """Broken invariants are errors; overdue attention warns.

    Warnings: expected foalings past their date with no foaling
    recorded, rechecks overdue, and booked coverings whose day
    has passed without completion or cancellation.
    """
    if not breeding_tables_present(store):
        return missing_health("breeding", status="error")
    metrics = breeding_metrics(store)
    broken = invariant_health("breeding", metrics, _INVARIANTS)
    if broken is not None:
        return {**broken, "metrics": metrics}
    day = parse_iso_date(today, "today")
    due = due_report(store, today=day, window_days=0)
    overdue_foalings = _overdue_count(due["expected_foalings"])
    overdue_checks = _overdue_count(due["checks_due"])
    stale = _overdue_count(due["booked_coverings"])
    detail = (f"{metrics['profiles_total']} profiles,"
              f" {metrics['mares_in_foal']} mares in foal,"
              f" {overdue_foalings} foalings overdue,"
              f" {overdue_checks} checks overdue,"
              f" {stale} stale bookings")
    warn = bool(overdue_foalings or overdue_checks or stale)
    return {"status": "warn" if warn else "ok", "detail": detail,
            "metrics": metrics}



def _overdue_count(rows: object) -> int:
    """Overdue rows in a due-report list payload."""
    if not isinstance(rows, list):
        return 0
    return sum(1 for row in rows if isinstance(row, dict) and row.get("overdue"))
