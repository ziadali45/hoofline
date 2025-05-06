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
        out.append({"entity_type": "invoice", "entity_id": str(row["ref"]),
                    "recipient": _recipient(channel, _owner(conn, row["owner_id"])),
                    "subject": f"Invoice {row['ref']} {label} {row['due_on']}",
                    "body": f"Invoice {row['ref']} is {label} on {row['due_on']};"
                            f" balance {balance} USD cents.",
                    "due_date": str(row["due_on"])})
    return out
