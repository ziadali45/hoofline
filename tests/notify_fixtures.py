"""Shared notification fixtures: rules, queued messages, sweep sources.
Source rows use fixed dates so lead-window boundaries are exact.
"""

from __future__ import annotations

from tests.conftest import make_horse, make_owner

from hoofline import notifications
from hoofline.horse_records import set_shares
from hoofline.records import Page
from hoofline.store import Store
from hoofline.tack_items import add_item
from hoofline.tack_loans import loan_item
from hoofline.tack_maintenance import record_maintenance

STAMP, TODAY = "2027-01-01T09:00:00Z", "2027-01-05"


def make_rule(store: Store, code: str = "INV-DUE", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "code": code,
        "event": "invoice_due",
        "channel": "log",
        "lead_days": 3,
        "at": STAMP,
    }
    args.update(over)
    return notifications.set_rule(store, **args)  # type: ignore[arg-type]


def queue_one(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "rule": "INV-DUE",
        "entity_type": "invoice",
        "entity_id": "INV-TEST01",
        "recipient": "yard",
        "subject": "Invoice due",
        "body": "Balance 12000 USD cents.",
        "due_at": "2027-01-08",
        "at": STAMP,
    }
    args.update(over)
    return notifications.queue_notification(store, **args)  # type: ignore[arg-type]


def owner_with_email(store: Store, name: str = "Sam Reed") -> dict[str, object]:
    return make_owner(store, name, email="sam@example.com", phone="+447700900123")


def owned_horse(
    store: Store,
    owner: dict[str, object],
    name: str = "Amber",
) -> dict[str, object]:
    horse = make_horse(store, name)
    set_shares(store, str(horse["ref"]), actor="jo", shares=[(int(str(owner["id"])), 10000, True)])
    return horse


def seed_invoice(
    store: Store,
    owner_id: int,
    *,
    ref: str = "INV-SEED01",
    due_on: str = "2027-01-08",
    status: str = "issued",
    total_cents: int = 12000,
    paid_cents: int = 0,
    credited_cents: int = 0,
) -> None:
    _insert(
        store,
        "INSERT INTO invoices (ref, owner_id, kind, period_start, period_end,"
        " issued_on, due_on, terms_days, status, subtotal_cents, tax_cents, total_cents,"
        " paid_cents, credited_cents, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, 'manual', '2027-01-01', '2027-01-31', '2027-01-01', ?, 14, ?,"
        " ?, 0, ?, ?, ?, ?, 'seed', ?, 'seed')",
        (
            ref,
            owner_id,
            due_on,
            status,
            total_cents,
            total_cents,
            paid_cents,
            credited_cents,
            STAMP,
            STAMP,
        ),
    )


def _insert(store: Store, sql: str, params: tuple[object, ...]) -> None:
    with store.transaction() as conn:
        conn.execute(sql, params)


def seed_programme(
    store: Store,
    horse_id: int,
    *,
    kind: str = "vaccination",
    next_due_on: str = "2027-01-07",
    status: str = "active",
) -> None:
    table, field, label = (
        ("vaccination_programmes", "vaccine", "flu")
        if kind == "vaccination"
        else ("worming_programmes", "product", "wormer")
    )
    _insert(
        store,
        f"INSERT INTO {table} (horse_id, {field}, interval_days, next_due_on,"
        " status, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, 180, ?, ?, ?, 'seed', ?, 'seed')",
        (horse_id, label, next_due_on, status, STAMP, STAMP),
    )


def seed_visit(
    store: Store,
    horse_id: int,
    *,
    scheduled_at: str = "2027-01-06T10:00:00Z",
    status: str = "scheduled",
) -> None:
    _insert(
        store,
        "INSERT INTO professionals (ref, kind, name, status, created_at,"
        " created_by, updated_at, updated_by) VALUES ('PRO-SEED01', 'vet',"
        " 'Dr Vale', 'active', ?, 'seed', ?, 'seed')",
        (STAMP, STAMP),
    )
    _insert(
        store,
        "INSERT INTO visits (ref, horse_id, professional_id, scheduled_at,"
        " ends_at, duration_min, kind, status, created_at, created_by, updated_at,"
        " updated_by) VALUES ('VIS-SEED01', ?, 1, ?, '2027-01-06T11:00:00Z', 60,"
        " 'routine', ?, ?, 'seed', ?, 'seed')",
        (horse_id, scheduled_at, status, STAMP, STAMP),
    )


def seed_lesson(
    store: Store, owner_id: int, *, starts_at: str = "2027-01-06T09:00:00Z", status: str = "booked"
) -> None:
    _insert(
        store,
        "INSERT INTO instructors (ref, name, hourly_cents, status, created_at,"
        " created_by, updated_at, updated_by) VALUES ('INS-SEED01', 'Pat Lane',"
        " 4500, 'active', ?, 'seed', ?, 'seed')",
        (STAMP, STAMP),
    )
    _insert(
        store,
        "INSERT INTO lesson_types (code, name, duration_min, price_cents,"
        " max_riders, tax_bp, created_at, created_by, updated_at, updated_by)"
        " VALUES ('PRIVATE', 'Private', 60, 6000, 2, 1000, ?, 'seed', ?, 'seed')",
        (STAMP, STAMP),
    )
    _insert(
        store,
        "INSERT INTO lessons (ref, type_id, instructor_id, starts_at, ends_at,"
        " duration_min, status, price_cents, tax_bp, tax_cents,"
        " instructor_hourly_cents, credit_state, created_at, created_by, updated_at,"
        " updated_by) VALUES ('LES-SEED01', 1, 1, ?, '2027-01-06T10:00:00Z', 60, ?,"
        " 6000, 1000, 600, 4500, 'none', ?, 'seed', ?, 'seed')",
        (starts_at, status, STAMP, STAMP),
    )
    _insert(
        store,
        "INSERT INTO lesson_riders (lesson_id, owner_id, rider_name, created_at,"
        " created_by, updated_at, updated_by) VALUES (1, ?, 'Sam', ?, 'seed', ?, 'seed')",
        (owner_id, STAMP, STAMP),
    )


def seed_passport(store: Store, horse_id: int, *, expires_on: str = "2027-01-20") -> None:
    _insert(
        store,
        "INSERT INTO passports (horse_id, number, issuer, issued_on, expires_on,"
        " microchip, created_at, created_by, updated_at, updated_by) VALUES"
        " (?, 'P123', 'FEI', '2020-01-01', ?, '123456789012345', ?, 'seed', ?, 'seed')",
        (horse_id, expires_on, STAMP, STAMP),
    )


def seed_stock(
    store: Store, *, on_hand_x100: int = 500, reorder_x100: int = 1000, status: str = "active"
) -> None:
    _insert(
        store,
        "INSERT INTO stock_items (ref, name, kind, unit, reorder_level_x100,"
        " avg_cost_cents, status, created_at, created_by, updated_at, updated_by)"
        " VALUES ('STK-SEED01', 'Oats', 'feed', 'kg', ?, 200, ?, ?, 'seed', ?, 'seed')",
        (reorder_x100, status, STAMP, STAMP),
    )
    if on_hand_x100:
        _insert(
            store,
            "INSERT INTO stock_movements (item_id, kind, qty_x100,"
            " unit_cost_cents, at, actor) VALUES (1, 'receipt', ?, 200, ?, 'seed')",
            (on_hand_x100, STAMP),
        )


def seed_contract(
    store: Store,
    horse_id: int,
    owner_id: int,
    *,
    termination_on: str = "2027-01-07",
    status: str = "notice",
) -> None:
    _insert(
        store,
        "INSERT INTO contracts (ref, horse_id, owner_id, package, monthly_cents,"
        " starts_on, notice_days, status, notice_given_on, termination_on, created_at,"
        " created_by, updated_at, updated_by) VALUES ('CON-SEED01', ?, ?, 'full',"
        " 90000, '2026-01-01', 30, ?, '2026-12-08', ?, ?, 'seed', ?, 'seed')",
        (horse_id, owner_id, status, termination_on, STAMP, STAMP),
    )


def seed_tack(store: Store) -> None:
    """Real tack rows: fit check due 2027-01-06, loan overdue 2027-01-02."""
    saddle = add_item(
        store,
        actor="jo",
        kind="saddle",
        name="Seed saddle",
        size="17.5",
        owner_ref=None,
        condition="good",
        purchase_cents=120000,
        purchased_on="2026-01-01",
    )
    record_maintenance(
        store,
        actor="jo",
        ref=str(saddle["ref"]),
        kind="fit_check",
        on="2026-07-10",
        cost_cents=5000,
    )
    bridle = add_item(
        store,
        actor="jo",
        kind="bridle",
        name="Seed bridle",
        size=None,
        owner_ref=None,
        condition="good",
        purchase_cents=20000,
        purchased_on="2026-01-01",
    )
    loan_item(
        store,
        actor="jo",
        ref=str(bridle["ref"]),
        borrower="Ana Ruiz",
        due_on="2027-01-02",
        out_at="2026-12-20T09:00:00Z",
    )


def page_values(page: dict[str, object], key: str) -> list[object]:
    items = page["items"]
    assert isinstance(items, list)
    return [item[key] for item in items]



def listed_notifications(store: Store) -> list[dict[str, object]]:
    items = notifications.list_notifications(store, page=Page(limit=100), sort="due_at")["items"]
    assert isinstance(items, list)
    return items
