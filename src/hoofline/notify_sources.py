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
    if owner is None:
        return "yard"
    field = {"email": "email", "sms": "phone"}.get(channel)
    return str(owner[field]) if field and owner.get(field) else str(owner["ref"])


def _owner(conn: sqlite3.Connection, owner_id: object) -> dict[str, object] | None:
    row = conn.execute("SELECT * FROM owners WHERE id = ?", (owner_id,)).fetchone()
    return dict(row) if row is not None else None


def window_end(today: date, lead_days: int) -> str:
    return (today + timedelta(days=lead_days)).isoformat()


def invoice_candidates(conn: sqlite3.Connection, *, event: str, channel: str,
                       today: date, lead_days: int) -> list[Candidate]:
    """Invoice due (upcoming) or overdue, balance still outstanding."""
    clause, params = (("due_on BETWEEN ? AND ?",
                       (today.isoformat(), window_end(today, lead_days)))
                      if event == "invoice_due" else ("due_on < ?", (today.isoformat(),)))
    rows = conn.execute(
        f"SELECT * FROM invoices WHERE {clause}"
        " AND status IN ('issued', 'part_paid', 'overdue')"
        " AND total_cents - paid_cents - credited_cents > 0 ORDER BY due_on, ref",
        params).fetchall()
    out: list[Candidate] = []
    for row in rows:
        balance = int(row["total_cents"]) - int(row["paid_cents"]) - int(row["credited_cents"])
        label = "due" if event == "invoice_due" else "overdue"
        out.append(_cand("invoice", row["ref"],
                         _recipient(channel, _owner(conn, row["owner_id"])),
                         f"Invoice {row['ref']} {label} {row['due_on']}",
                         f"Invoice {row['ref']} is {label} on {row['due_on']};"
                         f" balance {balance} USD cents.", row["due_on"]))
    return out


def _horse_owner(conn: sqlite3.Connection, horse_id: object) -> dict[str, object] | None:
    row = conn.execute(
        "SELECT o.* FROM horse_owners ho JOIN owners o ON o.id = ho.owner_id"
        " WHERE ho.horse_id = ? AND ho.is_primary = 1", (horse_id,)).fetchone()
    return dict(row) if row is not None else None


def _cand(entity_type: str, entity_id: object, recipient: str, subject: str,
          body: str, due_date: object) -> Candidate:
    return {"entity_type": entity_type, "entity_id": str(entity_id),
            "recipient": recipient, "subject": subject, "body": body,
            "due_date": str(due_date)}


_PROGRAMMES = {"vaccination_due": ("vaccination_programmes", "vaccine", "Vaccination"),
               "worming_due": ("worming_programmes", "product", "Worming")}


def programme_candidates(conn: sqlite3.Connection, *, event: str, channel: str,
                         today: date, lead_days: int) -> list[Candidate]:
    """Vaccination/worming programmes due within the lead window."""
    table, field, label = _PROGRAMMES[event]
    rows = conn.execute(
        f"SELECT p.*, h.ref AS horse_ref, h.name AS horse_name FROM {table} p"
        " JOIN horses h ON h.id = p.horse_id"
        " WHERE p.status = 'active' AND p.next_due_on <= ?"
        " ORDER BY p.next_due_on, h.ref",
        (window_end(today, lead_days),)).fetchall()
    return [_cand(event.removesuffix("_due") + "_programme", row["id"],
                  _recipient(channel, _horse_owner(conn, row["horse_id"])),
                  f"{label} due for {row['horse_name']} ({row['horse_ref']})",
                  f"{label} {row[field]} for {row['horse_name']} is due"
                  f" {row['next_due_on']}.", row["next_due_on"]) for row in rows]


def visit_candidates(conn: sqlite3.Connection, *, channel: str, today: date,
                     lead_days: int) -> list[Candidate]:
    """Scheduled/confirmed visits inside ``[today, today + lead]``."""
    rows = conn.execute(
        "SELECT v.*, h.name AS horse_name, h.ref AS horse_ref,"
        " p.name AS pro_name FROM visits v JOIN horses h ON h.id = v.horse_id"
        " JOIN professionals p ON p.id = v.professional_id"
        " WHERE v.status IN ('scheduled', 'confirmed')"
        " AND date(v.scheduled_at) BETWEEN ? AND ? ORDER BY v.scheduled_at, v.ref",
        (today.isoformat(), window_end(today, lead_days))).fetchall()
    return [_cand("visit", row["ref"],
                  _recipient(channel, _horse_owner(conn, row["horse_id"])),
                  f"Visit {row['ref']} for {row['horse_name']} {row['scheduled_at']}",
                  f"{row['kind']} visit by {row['pro_name']} for"
                  f" {row['horse_name']} ({row['horse_ref']}) at {row['scheduled_at']}.",
                  str(row["scheduled_at"])[:10]) for row in rows]


def lesson_candidates(conn: sqlite3.Connection, *, channel: str, today: date,
                      lead_days: int) -> list[Candidate]:
    """Booked lessons inside ``[today, today + lead]``."""
    rows = conn.execute(
        "SELECT l.*, i.name AS instructor_name FROM lessons l"
        " JOIN instructors i ON i.id = l.instructor_id"
        " WHERE l.status = 'booked' AND date(l.starts_at) BETWEEN ? AND ?"
        " ORDER BY l.starts_at, l.ref",
        (today.isoformat(), window_end(today, lead_days))).fetchall()
    out: list[Candidate] = []
    for row in rows:
        rider = conn.execute(
            "SELECT o.* FROM lesson_riders r JOIN owners o ON o.id = r.owner_id"
            " WHERE r.lesson_id = ? ORDER BY o.ref LIMIT 1", (row["id"],)).fetchone()
        owner = dict(rider) if rider is not None else (
            _horse_owner(conn, row["horse_id"]) if row["horse_id"] else None)
        out.append(_cand("lesson", row["ref"], _recipient(channel, owner),
                         f"Lesson {row['ref']} {row['starts_at']}",
                         f"Lesson with {row['instructor_name']} starts"
                         f" {row['starts_at']}, price {row['price_cents']} USD cents.",
                         str(row["starts_at"])[:10]))
    return out
