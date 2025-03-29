"""Competition classes (migration 66): fee, capacity, listing.

Classes may be added, repriced, or resized only while their
competition is draft or open. Repricing never rewrites entered
fees, which are snapshots taken at entry time; resizing may not
drop capacity below the live entry count.
"""

from __future__ import annotations

import sqlite3

from hoofline.competition_common import (
    MAX_ENTRIES_LIMIT,
    audit,
    class_code,
    class_view,
    fetch_ref,
)
from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor, require_int, require_money_cents, require_text


def fetch_class(
    conn: sqlite3.Connection, competition: dict[str, object], code: str
) -> dict[str, object]:
    """The one class lookup (by competition + normalized code)."""
    cleaned = class_code(code)
    row = conn.execute(
        "SELECT * FROM competition_classes WHERE competition_id = ? AND code = ?",
        (competition["id"], cleaned),
    ).fetchone()
    if row is None:
        raise NotFoundError("competition class not found", detail=cleaned)
    return dict(row)


def require_classes_editable(competition: dict[str, object]) -> None:
    if competition["status"] not in ("draft", "open"):
        raise ConflictError(
            "classes are frozen once entries close", detail=str(competition["status"])
        )


def add_class(
    store: Store,
    *,
    actor: str,
    competition_ref: str,
    code: str,
    name: str,
    entry_fee_cents: int,
    max_entries: int,
) -> dict[str, object]:
    """Add a class to a draft/open competition; code unique within it."""
    who = require_actor(actor)
    cleaned = class_code(code)
    clean_name = require_text(name, "name", max_length=120)
    fee = require_money_cents(entry_fee_cents, "entry_fee_cents")
    cap = require_int(max_entries, "max_entries", minimum=1, maximum=MAX_ENTRIES_LIMIT)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        competition = fetch_ref(conn, "competition", competition_ref)
        require_classes_editable(competition)
        clash = conn.execute(
            "SELECT id FROM competition_classes WHERE competition_id = ? AND code = ?",
            (competition["id"], cleaned),
        ).fetchone()
        if clash is not None:
            raise ConflictError("class code already exists in competition", detail=cleaned)
        conn.execute(
            "INSERT INTO competition_classes (competition_id, code, name, entry_fee_cents,"
            " max_entries, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (competition["id"], cleaned, clean_name, fee, cap, stamp, who, stamp, who),
        )
        audit(conn, who, "competition.class_add", str(competition["ref"]), {"code": cleaned}, stamp)
        row = fetch_class(conn, competition, cleaned)
    return class_view(row)


_CLASS_SELECT = (
    "SELECT c.*, comp.ref AS competition_ref,"
    " (SELECT COUNT(*) FROM competition_entries e"
    "  WHERE e.class_id = c.id AND e.status != 'withdrawn') AS entries_live"
    " FROM competition_classes c JOIN competitions comp ON comp.id = c.competition_id"
)
_CLASS_SORTS = {"code": "c.code", "name": "c.name", "entry_fee_cents": "c.entry_fee_cents"}


def list_classes(
    store: Store, *, competition_ref: str, page: Page, sort: str = "code"
) -> dict[str, object]:
    """Paged classes of one competition, with live counts and places left."""
    field, descending = require_sort(sort, tuple(_CLASS_SORTS))
    direction = "DESC" if descending else "ASC"
    with store.transaction() as conn:
        competition = fetch_ref(conn, "competition", competition_ref)
    rows = store.query(
        f"{_CLASS_SELECT} WHERE c.competition_id = ?"
        f" ORDER BY {_CLASS_SORTS[field]} {direction}, c.id LIMIT ? OFFSET ?",
        (competition["id"], page.limit, page.offset),
    )
    total_row = store.query_one(
        "SELECT COUNT(*) AS n FROM competition_classes WHERE competition_id = ?",
        (competition["id"],),
    )
    total = int(str(total_row["n"])) if total_row else 0
    return page_of([class_view(row) for row in rows], total, page)


def get_class(store: Store, *, competition_ref: str, code: str) -> dict[str, object]:
    with store.transaction() as conn:
        competition = fetch_ref(conn, "competition", competition_ref)
        row = fetch_class(conn, competition, code)
    rows = store.query(f"{_CLASS_SELECT} WHERE c.id = ?", (row["id"],))
    return class_view(rows[0])


def _update_class(
    store: Store, *, actor: str, competition_ref: str, code: str, column: str, value: int
) -> dict[str, object]:
    """The one class-update path; ``column`` is a fixed internal name."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        competition = fetch_ref(conn, "competition", competition_ref)
        require_classes_editable(competition)
        row = fetch_class(conn, competition, code)
        if column == "max_entries":
            live = conn.execute(
                "SELECT COUNT(*) FROM competition_entries"
                " WHERE class_id = ? AND status != 'withdrawn'",
                (row["id"],),
            ).fetchone()
            if live is not None and value < int(live[0]):
                raise ConflictError(
                    "capacity is below live entries", detail=f"{value} < {int(live[0])}"
                )
        conn.execute(
            f"UPDATE competition_classes SET {column} = ?, updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (value, stamp, who, row["id"]),
        )
        detail = {"code": str(row["code"]), column: value}
        audit(conn, who, f"competition.class_{column}", str(competition["ref"]), detail, stamp)
    return get_class(store, competition_ref=competition_ref, code=code)


def set_class_fee(
    store: Store, *, actor: str, competition_ref: str, code: str, entry_fee_cents: int
) -> dict[str, object]:
    """Reprice a class; entered fee snapshots do not follow."""
    fee = require_money_cents(entry_fee_cents, "entry_fee_cents")
    return _update_class(
        store,
        actor=actor,
        competition_ref=competition_ref,
        code=code,
        column="entry_fee_cents",
        value=fee,
    )


def set_class_capacity(
    store: Store, *, actor: str, competition_ref: str, code: str, max_entries: int
) -> dict[str, object]:
    cap = require_int(max_entries, "max_entries", minimum=1, maximum=MAX_ENTRIES_LIMIT)
    return _update_class(
        store,
        actor=actor,
        competition_ref=competition_ref,
        code=code,
        column="max_entries",
        value=cap,
    )
