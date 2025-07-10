"""Shared notification fixtures: rules, queued messages, sweep sources.
Source rows use fixed dates so lead-window boundaries are exact.
"""

from __future__ import annotations

from tests.conftest import make_horse, make_owner

from hoofline import notifications  # facade under test
from hoofline.horse_records import set_shares
from hoofline.store import Store

STAMP, TODAY = "2027-01-01T09:00:00Z", "2027-01-05"


def make_rule(store: Store, code: str = "INV-DUE", **over: object) -> dict[str, object]:
    args: dict[str, object] = {"actor": "jo", "code": code, "event": "invoice_due",
                               "channel": "log", "lead_days": 3, "at": STAMP}
    args.update(over)
    return notifications.set_rule(store, **args)  # type: ignore[arg-type]


def queue_one(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {"actor": "jo", "rule": "INV-DUE", "entity_type": "invoice",
                               "entity_id": "INV-TEST01", "recipient": "yard",
                               "subject": "Invoice due", "body": "Balance 12000 USD cents.",
                               "due_at": "2027-01-08", "at": STAMP}
    args.update(over)
    return notifications.queue_notification(store, **args)  # type: ignore[arg-type]


def owner_with_email(store: Store, name: str = "Sam Reed") -> dict[str, object]:
    return make_owner(store, name, email="sam@example.com", phone="+447700900123")


def owned_horse(store: Store, owner: dict[str, object], name: str = "Amber",
                ) -> dict[str, object]:
    horse = make_horse(store, name)
    set_shares(store, str(horse["ref"]), actor="jo", shares=[(int(str(owner["id"])), 10000, True)])
    return horse


def seed_invoice(store: Store, owner_id: int, *, ref: str = "INV-SEED01",
                 due_on: str = "2027-01-08", status: str = "issued",
                 total_cents: int = 12000, paid_cents: int = 0, credited_cents: int = 0,
                 ) -> None:
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO invoices (ref, owner_id, kind, period_start, period_end, issued_on,"
            " due_on, terms_days, status, subtotal_cents, tax_cents, total_cents, paid_cents,"
            " credited_cents, created_at, created_by, updated_at, updated_by) VALUES"
            " (?, ?, 'manual', '2027-01-01', '2027-01-31', '2027-01-01', ?, 14, ?, ?, 0,"
            " ?, ?, ?, ?, 'seed', ?, 'seed')",
            (ref, owner_id, due_on, status, total_cents, total_cents, paid_cents,
             credited_cents, STAMP, STAMP))
