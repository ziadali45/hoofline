"""Sweep sources: one candidate query per notification event.

Candidates (entity, recipient, subject, body, due_date) for a rule's
lead window, inclusive: ``due <= today + lead`` for due/expiry,
``[today, today + lead]`` for tomorrow-style, strictly past for
overdue. Recipients: owner (email/phone by channel, else ref) or
``yard``. Money is integer USD cents.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

Candidate = dict[str, str]


def _recipient(channel: str, owner: dict[str, object] | None) -> str:
    field = {"email": "email", "sms": "phone"}.get(channel)
    if owner is None:
        return "yard"
    return str(owner[field]) if field and owner.get(field) else str(owner["ref"])


def _owner_row(conn: sqlite3.Connection, sql: str, param: object) -> dict[str, object] | None:
    row = conn.execute(sql, (param,)).fetchone()
    return dict(row) if row is not None else None


def _owner(conn: sqlite3.Connection, owner_id: object) -> dict[str, object] | None:
    return _owner_row(conn, "SELECT * FROM owners WHERE id = ?", owner_id)


def window_end(today: date, lead_days: int) -> str:
    return (today + timedelta(days=lead_days)).isoformat()


def invoice_candidates(
    conn: sqlite3.Connection, *, event: str, channel: str, today: date, lead_days: int
) -> list[Candidate]:
    """Invoice due (upcoming) or overdue, balance still outstanding."""
    clause, params = (
        ("due_on BETWEEN ? AND ?", (today.isoformat(), window_end(today, lead_days)))
        if event == "invoice_due"
        else ("due_on < ?", (today.isoformat(),))
    )
    rows = conn.execute(
        f"SELECT * FROM invoices WHERE {clause}"
        " AND status IN ('issued', 'part_paid', 'overdue')"
        " AND total_cents - paid_cents - credited_cents > 0 ORDER BY due_on, ref",
        params,
    ).fetchall()
    out: list[Candidate] = []
    for row in rows:
        balance = int(row["total_cents"]) - int(row["paid_cents"]) - int(row["credited_cents"])
        label = "due" if event == "invoice_due" else "overdue"
        out.append(
            _cand(
                "invoice",
                row["ref"],
                _recipient(channel, _owner(conn, row["owner_id"])),
                f"Invoice {row['ref']} {label} {row['due_on']}",
                f"Invoice {row['ref']} is {label} on {row['due_on']}; balance {balance} USD cents.",
                row["due_on"],
            )
        )
    return out


def _horse_owner(conn: sqlite3.Connection, horse_id: object) -> dict[str, object] | None:
    return _owner_row(
        conn,
        "SELECT o.* FROM horse_owners ho JOIN owners o"
        " ON o.id = ho.owner_id WHERE ho.horse_id = ? AND ho.is_primary = 1",
        horse_id,
    )


def _cand(
    entity_type: str, entity_id: object, recipient: str, subject: str, body: str, due_date: object
) -> Candidate:
    return {
        "entity_type": entity_type,
        "entity_id": str(entity_id),
        "recipient": recipient,
        "subject": subject,
        "body": body,
        "due_date": str(due_date),
    }


_PROGRAMMES = {
    "vaccination_due": ("vaccination_programmes", "vaccine", "Vaccination"),
    "worming_due": ("worming_programmes", "product", "Worming"),
}


def programme_candidates(
    conn: sqlite3.Connection, *, event: str, channel: str, today: date, lead_days: int
) -> list[Candidate]:
    """Vaccination/worming programmes due within the lead window."""
    table, field, label = _PROGRAMMES[event]
    rows = conn.execute(
        f"SELECT p.*, h.ref AS horse_ref, h.name AS horse_name FROM {table} p"
        " JOIN horses h ON h.id = p.horse_id"
        " WHERE p.status = 'active' AND p.next_due_on <= ?"
        " ORDER BY p.next_due_on, h.ref",
        (window_end(today, lead_days),),
    ).fetchall()
    return [
        _cand(
            event.removesuffix("_due") + "_programme",
            row["id"],
            _recipient(channel, _horse_owner(conn, row["horse_id"])),
            f"{label} due for {row['horse_name']} ({row['horse_ref']})",
            f"{label} {row[field]} for {row['horse_name']} is due {row['next_due_on']}.",
            row["next_due_on"],
        )
        for row in rows
    ]


def visit_candidates(
    conn: sqlite3.Connection, *, channel: str, today: date, lead_days: int
) -> list[Candidate]:
    """Scheduled/confirmed visits inside ``[today, today + lead]``."""
    rows = conn.execute(
        "SELECT v.*, h.name AS horse_name, h.ref AS horse_ref,"
        " p.name AS pro_name FROM visits v JOIN horses h ON h.id = v.horse_id"
        " JOIN professionals p ON p.id = v.professional_id"
        " WHERE v.status IN ('scheduled', 'confirmed')"
        " AND date(v.scheduled_at) BETWEEN ? AND ? ORDER BY v.scheduled_at, v.ref",
        (today.isoformat(), window_end(today, lead_days)),
    ).fetchall()
    return [
        _cand(
            "visit",
            row["ref"],
            _recipient(channel, _horse_owner(conn, row["horse_id"])),
            f"Visit {row['ref']} for {row['horse_name']} {row['scheduled_at']}",
            f"{row['kind']} visit by {row['pro_name']} for"
            f" {row['horse_name']} ({row['horse_ref']}) at {row['scheduled_at']}.",
            str(row["scheduled_at"])[:10],
        )
        for row in rows
    ]


def lesson_candidates(
    conn: sqlite3.Connection, *, channel: str, today: date, lead_days: int
) -> list[Candidate]:
    """Booked lessons inside ``[today, today + lead]``."""
    rows = conn.execute(
        "SELECT l.*, i.name AS instructor_name FROM lessons l"
        " JOIN instructors i ON i.id = l.instructor_id"
        " WHERE l.status = 'booked' AND date(l.starts_at) BETWEEN ? AND ?"
        " ORDER BY l.starts_at, l.ref",
        (today.isoformat(), window_end(today, lead_days)),
    ).fetchall()
    out: list[Candidate] = []
    for row in rows:
        owner = _owner_row(
            conn,
            "SELECT o.* FROM lesson_riders r JOIN owners o"
            " ON o.id = r.owner_id WHERE r.lesson_id = ?"
            " ORDER BY o.ref LIMIT 1",
            row["id"],
        ) or (_horse_owner(conn, row["horse_id"]) if row["horse_id"] else None)
        out.append(
            _cand(
                "lesson",
                row["ref"],
                _recipient(channel, owner),
                f"Lesson {row['ref']} {row['starts_at']}",
                f"Lesson with {row['instructor_name']} starts"
                f" {row['starts_at']}, price {row['price_cents']} USD cents.",
                str(row["starts_at"])[:10],
            )
        )
    return out


def passport_candidates(
    conn: sqlite3.Connection, *, channel: str, today: date, lead_days: int
) -> list[Candidate]:
    """Passports expiring within the lead window (expired included)."""
    rows = conn.execute(
        "SELECT p.*, h.name AS horse_name, h.ref AS horse_ref FROM passports p"
        " JOIN horses h ON h.id = p.horse_id WHERE h.status != 'deceased'"
        " AND p.expires_on <= ? ORDER BY p.expires_on, h.ref",
        (window_end(today, lead_days),),
    ).fetchall()
    return [
        _cand(
            "passport",
            row["horse_ref"],
            _recipient(channel, _horse_owner(conn, row["horse_id"])),
            f"Passport for {row['horse_name']} expires {row['expires_on']}",
            f"Passport {row['number']} ({row['issuer']}) for"
            f" {row['horse_name']} expires {row['expires_on']}.",
            row["expires_on"],
        )
        for row in rows
    ]


def stock_candidates(conn: sqlite3.Connection, *, today: date) -> list[Candidate]:
    """Active stock at/below reorder level; due today, so daily."""
    rows = conn.execute(
        "SELECT i.*, COALESCE(SUM(m.qty_x100), 0) AS on_hand_x100"
        " FROM stock_items i LEFT JOIN stock_movements m ON m.item_id = i.id"
        " WHERE i.status = 'active' GROUP BY i.id"
        " HAVING on_hand_x100 <= i.reorder_level_x100 ORDER BY i.ref"
    ).fetchall()
    return [
        _cand(
            "stock_item",
            row["ref"],
            "yard",
            f"Stock reorder: {row['name']} ({row['ref']})",
            f"{row['name']} on hand {row['on_hand_x100']} x100 {row['unit']},"
            f" reorder level {row['reorder_level_x100']} x100.",
            today.isoformat(),
        )
        for row in rows
    ]


def contract_candidates(
    conn: sqlite3.Connection, *, channel: str, today: date, lead_days: int
) -> list[Candidate]:
    """Contracts in notice whose termination lands in the window."""
    rows = conn.execute(
        "SELECT c.*, h.name AS horse_name FROM contracts c"
        " JOIN horses h ON h.id = c.horse_id WHERE c.status = 'notice'"
        " AND c.termination_on IS NOT NULL AND c.termination_on <= ?"
        " ORDER BY c.termination_on, c.ref",
        (window_end(today, lead_days),),
    ).fetchall()
    return [
        _cand(
            "contract",
            row["ref"],
            _recipient(channel, _owner(conn, row["owner_id"])),
            f"Contract {row['ref']} notice ends {row['termination_on']}",
            f"Livery contract for {row['horse_name']} ends"
            f" {row['termination_on']}; monthly {row['monthly_cents']} USD cents.",
            row["termination_on"],
        )
        for row in rows
    ]


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")}


def tack_candidates(
    conn: sqlite3.Connection, *, event: str, today: date, lead_days: int
) -> list[Candidate]:
    """Tack fit-check due / loan overdue from the group-13 tables.

    The column guard keeps the sweep working on a database that
    has not applied the tack migrations (70-74) yet.
    """
    if event == "tack_fit_due":
        if not {"item_id", "kind", "next_due_on"} <= _columns(conn, "tack_maintenance"):
            return []
        rows = conn.execute(
            "SELECT item_id, MIN(next_due_on) AS due FROM tack_maintenance"
            " WHERE kind = 'fit_check' AND next_due_on IS NOT NULL AND next_due_on <= ?"
            " GROUP BY item_id ORDER BY due, item_id",
            (window_end(today, lead_days),),
        ).fetchall()
        return [
            _cand(
                "tack_item",
                row["item_id"],
                "yard",
                f"Tack fit check due {row['due']}",
                f"Saddle fit check for tack item {row['item_id']} is due {row['due']}.",
                row["due"],
            )
            for row in rows
        ]
    if not {"item_id", "borrower", "due_on", "returned_at"} <= _columns(conn, "tack_loans"):
        return []
    rows = conn.execute(
        "SELECT * FROM tack_loans WHERE returned_at IS NULL AND due_on < ?"
        " ORDER BY due_on, item_id",
        (today.isoformat(),),
    ).fetchall()
    return [
        _cand(
            "tack_loan",
            row["item_id"],
            str(row["borrower"]),
            f"Tack loan overdue since {row['due_on']}",
            f"Tack item {row['item_id']} loaned to {row['borrower']} was due back {row['due_on']}.",
            row["due_on"],
        )
        for row in rows
    ]


def candidates_for(
    conn: sqlite3.Connection, *, event: str, channel: str, today: date, lead_days: int
) -> list[Candidate]:
    """Dispatch one rule event to its source query."""
    if event in ("invoice_due", "invoice_overdue") or event in _PROGRAMMES:
        source = invoice_candidates if event.startswith("invoice") else programme_candidates
        return source(conn, event=event, channel=channel, today=today, lead_days=lead_days)
    if event == "stock_reorder":
        return stock_candidates(conn, today=today)
    simple = {
        "visit_tomorrow": visit_candidates,
        "lesson_tomorrow": lesson_candidates,
        "passport_expiry": passport_candidates,
        "contract_notice_end": contract_candidates,
    }
    if event in simple:
        return simple[event](conn, channel=channel, today=today, lead_days=lead_days)
    return tack_candidates(conn, event=event, today=today, lead_days=lead_days)
