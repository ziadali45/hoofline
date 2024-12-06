"""Read paths for vaccination/worming programmes: due and history."""

from __future__ import annotations

from datetime import timedelta

from hoofline.health_common import horse_id as _horse_id
from hoofline.health_common import paged, window_days, yard_date
from hoofline.programmes import ProgrammeKind, programme_view
from hoofline.records import Page
from hoofline.store import Store


def due_programmes(
    store: Store,
    kind: ProgrammeKind,
    *,
    today: str,
    window: int,
    horse_id: int | None = None,
) -> list[dict[str, object]]:
    """Active programmes due by ``today + window`` (inclusive)."""
    day = yard_date(today, "today")
    horizon = (day + timedelta(days=window_days(window))).isoformat()
    sql = f"SELECT * FROM {kind.programmes} WHERE status = 'active' AND next_due_on <= ?"
    params: tuple[object, ...] = (horizon,)
    if horse_id is not None:
        sql += " AND horse_id = ?"
        params += (_horse_id(horse_id),)
    rows = store.query(sql + " ORDER BY next_due_on, horse_id, id", params)
    items: list[dict[str, object]] = []
    for row in rows:
        due = yard_date(str(row["next_due_on"]), "next_due_on")
        view = programme_view(kind, row)
        view["programme_kind"] = kind.stem
        view["days_until_due"] = (due - day).days
        view["overdue"] = due < day
        items.append(view)
    return items


def list_records(
    store: Store,
    kind: ProgrammeKind,
    *,
    page: Page,
    sort: str = "-given_on",
    horse_id: int | None = None,
) -> dict[str, object]:
    filters: list[tuple[str, object]] = []
    if horse_id is not None:
        filters.append(("horse_id", _horse_id(horse_id)))
    columns = {"given_on": "given_on", "horse_id": "horse_id", "id": "id"}
    return paged(
        store,
        table=kind.records,
        filters=filters,
        sort=sort,
        columns=columns,
        page=page,
        view=lambda row: dict(row),
    )
