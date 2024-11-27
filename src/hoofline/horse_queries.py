"""Horse read paths: list, show, passport warning, and stats.

Writes live in :mod:`hoofline.horses`, :mod:`hoofline.horse_records`,
and :mod:`hoofline.horse_care`; everything here is a bound-parameter
read with allow-listed sorting and pagination.
"""

from __future__ import annotations

from datetime import date

from hoofline.horses import SORTABLE, STATUSES, get_horse, resolve_today
from hoofline.records import Page, page_of, require_sort
from hoofline.store import Store
from hoofline.validation import MAX_NAME, require_choice, require_int, require_text

_COLUMNS = {field: field for field in SORTABLE}


def list_horses(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    status: str | None = None,
    search: str | None = None,
) -> dict[str, object]:
    """One page of horses; sort and filters are allow-listed, never raw."""
    field, descending = require_sort(sort, SORTABLE)
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", STATUSES))
    if search is not None:
        clauses.append("(name LIKE ? OR breed LIKE ? OR ref LIKE ?)")
        needle = f"%{require_text(search, 'search', max_length=MAX_NAME)}%"
        params += [needle, needle, needle]
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    total_row = store.query_one(f"SELECT COUNT(*) AS n FROM horses{where}", tuple(params))
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT * FROM horses{where} ORDER BY {_COLUMNS[field]} {direction}, id ASC"
        " LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    return page_of(rows, int(str(total_row["n"])) if total_row else 0, page)


def owners_of(store: Store, horse_id: int) -> list[dict[str, object]]:
    """Ownership shares for one horse, primary first then owner id."""
    return store.query(
        "SELECT owner_id, share_bp, is_primary FROM horse_owners"
        " WHERE horse_id = ? ORDER BY is_primary DESC, owner_id ASC",
        (require_int(horse_id, "horse_id", minimum=1),),
    )


def passport_warning(passport: dict[str, object] | None, today: date) -> str | None:
    """``expired``/``expires_soon`` (30-day window)/``missing`` or None."""
    if passport is None:
        return "missing"
    expires = date.fromisoformat(str(passport["expires_on"]))
    if expires < today:
        return "expired"
    if (expires - today).days <= 30:
        return "expires_soon"
    return None


def show_horse(store: Store, ref: str, *, today: date | None = None) -> dict[str, object]:
    """Horse plus owners, passport, active flags, and latest measurement."""
    horse = get_horse(store, ref)
    horse_id = int(str(horse["id"]))
    passport = store.query_one("SELECT * FROM passports WHERE horse_id = ?", (horse_id,))
    flags = store.query(
        "SELECT * FROM horse_flags WHERE horse_id = ? AND is_active = 1 ORDER BY id",
        (horse_id,),
    )
    latest = store.query_one(
        "SELECT * FROM horse_measurements WHERE horse_id = ?"
        " ORDER BY measured_on DESC, id DESC LIMIT 1",
        (horse_id,),
    )
    return {
        **horse,
        "owners": owners_of(store, horse_id),
        "passport": passport,
        "flags": flags,
        "latest_measurement": latest,
        "passport_warning": passport_warning(passport, resolve_today(today)),
    }


def horse_stats(store: Store, *, today: date | None = None) -> dict[str, object]:
    """Counts for metrics/health: by status, passport risk, active flags."""
    day = resolve_today(today)
    by_status = dict.fromkeys(STATUSES, 0)
    for row in store.query("SELECT status, COUNT(*) AS n FROM horses GROUP BY status"):
        by_status[str(row["status"])] = int(str(row["n"]))
    risk = store.query_one(
        "SELECT"
        " SUM(CASE WHEN p.id IS NULL THEN 1 ELSE 0 END) AS missing,"
        " SUM(CASE WHEN p.expires_on < ? THEN 1 ELSE 0 END) AS expired,"
        " SUM(CASE WHEN p.expires_on BETWEEN ? AND date(?, '+30 days')"
        " THEN 1 ELSE 0 END) AS expires_soon"
        " FROM horses h LEFT JOIN passports p ON p.horse_id = h.id"
        " WHERE h.status IN ('expected', 'resident', 'away')",
        (day.isoformat(), day.isoformat(), day.isoformat()),
    )
    flags = store.query_one("SELECT COUNT(*) AS n FROM horse_flags WHERE is_active = 1")
    stats: dict[str, object] = {
        "total": sum(by_status.values()),
        "by_status": by_status,
        "active_flags": int(str(flags["n"])) if flags else 0,
    }
    for key, column in (
        ("passport_missing", "missing"),
        ("passport_expired", "expired"),
        ("passport_expires_soon", "expires_soon"),
    ):
        stats[key] = int(str(risk[column] or 0)) if risk else 0
    return stats


def horse_health(store: Store) -> dict[str, object]:
    """Health summary: passport risk warns; counters for metrics."""
    table = store.query_one(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'horses'"
    )
    if table is None:
        return {"status": "warn", "detail": "horses table missing; run init", "counters": {}}
    stats = horse_stats(store)
    risk_keys = ("passport_missing", "passport_expired", "passport_expires_soon")
    risk = sum(int(str(stats[key])) for key in risk_keys)
    detail = (
        f"{stats['total']} horses, {stats['active_flags']} active flags, {risk} passport warnings"
    )
    counters: dict[str, int] = {}
    by_status = stats["by_status"]
    if isinstance(by_status, dict):
        for status, count in by_status.items():
            if int(str(count)):
                counters[f"horses_{status}"] = int(str(count))
    for key in (*risk_keys, "active_flags"):
        if int(str(stats[key])):
            counters[key] = int(str(stats[key]))
    return {"status": "warn" if risk else "ok", "detail": detail, "counters": counters}
