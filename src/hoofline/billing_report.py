"""Billing reports: statements, overdue sweep, late fees, metrics.

A statement's balance is the sum of its parts: open invoice
balances minus unapplied credit, with draft and void invoices
shown but excluded from money owed. The overdue sweep stores the
derived ``overdue`` status; late fees are their own new draft
invoice per overdue invoice, never an edit of the original.
"""

from __future__ import annotations

from datetime import date

from hoofline.billing_common import (
    audit,
    balance_of,
    late_fee_cents,
    setting_int,
)
from hoofline.errors import NotFoundError, ValidationError
from hoofline.invoices import LineInput, create_invoice_conn, view_conn
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_int

OPEN_STATUSES = ("issued", "part_paid", "overdue")


def statement(store: Store, *, owner_id: int) -> dict[str, object]:
    """Owner statement: every invoice, payments, credits, balance."""
    require_int(owner_id, "owner_id", minimum=1)
    owner = store.query_one("SELECT * FROM owners WHERE id = ?", (owner_id,))
    if owner is None:
        raise NotFoundError("owner not found", detail=str(owner_id))
    rows = store.query(
        "SELECT * FROM invoices WHERE owner_id = ? ORDER BY period_start, id",
        (owner_id,),
    )
    invoices = [view_conn(store.conn, row) for row in rows]
    open_rows = [row for row in rows if row["status"] in OPEN_STATUSES]
    invoiced = sum(int(str(row["total_cents"])) for row in open_rows)
    paid = sum(int(str(row["paid_cents"])) for row in open_rows)
    credited = sum(int(str(row["credited_cents"])) for row in open_rows)
    balance = sum(balance_of(row) for row in open_rows)
    credit_row = store.query_one(
        "SELECT COALESCE(SUM(amount_cents - applied_cents), 0) AS remaining"
        " FROM credit_notes WHERE owner_id = ?",
        (owner_id,),
    )
    credit_remaining = int(str(credit_row["remaining"])) if credit_row else 0
    return {
        "owner_id": owner_id,
        "owner_ref": str(owner["ref"]),
        "invoices": invoices,
        "open_invoice_count": len(open_rows),
        "invoiced_cents": invoiced,
        "paid_cents": paid,
        "credited_cents": credited,
        "balance_cents": balance,
        "credit_remaining_cents": credit_remaining,
        "net_balance_cents": balance - credit_remaining,
    }


def overdue_sweep(store: Store, *, actor: str, as_of: str) -> dict[str, object]:
    """Store ``overdue`` on open invoices past due with a balance.

    Idempotent: invoices already overdue are reported separately
    and never re-audited. ``as_of`` is explicit; no hidden today.
    """
    who = require_actor(actor)
    day = parse_iso_date(as_of, "as_of")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        rows = conn.execute(
            "SELECT * FROM invoices WHERE status IN ('issued', 'part_paid')"
            " AND due_on IS NOT NULL AND due_on < ? ORDER BY due_on, id",
            (day,),
        ).fetchall()
        moved: list[str] = []
        for raw in rows:
            row = dict(raw)
            if balance_of(row) <= 0:
                continue
            conn.execute(
                "UPDATE invoices SET status = 'overdue', updated_at = ?,"
                " updated_by = ? WHERE id = ?",
                (stamp, who, row["id"]),
            )
            audit(
                conn,
                who,
                "invoice.overdue",
                "invoice",
                str(row["ref"]),
                {"as_of": day, "due_on": row["due_on"], "balance_cents": balance_of(row)},
                stamp,
            )
            moved.append(str(row["ref"]))
        already = conn.execute(
            "SELECT ref FROM invoices WHERE status = 'overdue' AND due_on < ? ORDER BY due_on, id",
            (day,),
        ).fetchall()
        return {
            "as_of": day,
            "moved_to_overdue": moved,
            "overdue_refs": [str(row[0]) for row in already],
            "overdue_count": len(already),
        }


def _resolve_late_fee_terms(
    store: Store, bp: int | None, cap_cents: int | None
) -> tuple[int, int | None]:
    """Explicit arguments win; else settings; bp has no silent default."""
    resolved_bp = bp if bp is not None else setting_int(store.conn, "billing_late_fee_bp")
    resolved_cap = (
        cap_cents
        if cap_cents is not None
        else setting_int(store.conn, "billing_late_fee_cap_cents")
    )
    if resolved_bp is None:
        raise ValidationError(
            "late fee bp not given and billing_late_fee_bp setting is not configured"
        )
    return (
        require_int(resolved_bp, "late_fee_bp", minimum=0, maximum=10000),
        None
        if resolved_cap is None
        else require_int(resolved_cap, "late_fee_cap_cents", minimum=0),
    )


def generate_late_fees(
    store: Store,
    *,
    actor: str,
    as_of: str,
    bp: int | None = None,
    cap_cents: int | None = None,
    terms_days: int | None = None,
) -> dict[str, object]:
    """Draft one late-fee invoice per overdue balance; idempotent per day."""
    who, day = require_actor(actor), parse_iso_date(as_of, "as_of")
    fee_bp, cap = _resolve_late_fee_terms(store, bp, cap_cents)
    created: list[dict[str, object]] = []
    skipped: list[str] = []
    with store.transaction() as conn:
        rows = conn.execute(
            "SELECT * FROM invoices WHERE status IN ('issued', 'part_paid', 'overdue')"
            " AND due_on IS NOT NULL AND due_on < ? AND kind != 'late_fee'"
            " ORDER BY due_on, id",
            (day,),
        ).fetchall()
        for raw in rows:
            row = dict(raw)
            balance = balance_of(row)
            if balance <= 0:
                continue
            overdue_days = (date.fromisoformat(day) - date.fromisoformat(str(row["due_on"]))).days
            periods = (overdue_days + 29) // 30
            fee = late_fee_cents(balance, fee_bp, periods, cap)
            key = f"late:{row['ref']}:{day}"
            exists = conn.execute(
                "SELECT id FROM invoices WHERE generation_key = ?", (key,)
            ).fetchone()
            if fee == 0 or exists is not None:
                skipped.append(str(row["ref"]))
                continue
            line = LineInput(
                code="LATE-FEE",
                description=(
                    f"Late fee on {row['ref']}: {fee_bp} bp x {periods} started"
                    f" 30-day periods on {balance} cents balance"
                    + (f", capped at {cap} cents" if cap is not None else "")
                ),
                qty_x100=100,
                unit_cents=fee,
                tax_bp=0,
                contract_id=row["contract_id"] if isinstance(row["contract_id"], int) else None,
            )
            created_row = create_invoice_conn(
                conn,
                actor=who,
                owner_id=int(str(row["owner_id"])),
                contract_id=line.contract_id,
                kind="late_fee",
                period_start=str(row["due_on"]),
                period_end=day,
                lines=[line],
                terms_days=terms_days,
                generation_key=key,
                source_invoice_id=int(str(row["id"])),
            )
            created.append(view_conn(conn, created_row))
    return {
        "as_of": day,
        "bp": fee_bp,
        "cap_cents": cap,
        "created": created,
        "skipped_refs": skipped,
    }


def billing_metrics(store: Store) -> dict[str, object]:
    """Counts and money totals for health/metrics; zero-safe on empty."""
    by_status = {
        str(row["status"]): int(str(row["n"]))
        for row in store.query("SELECT status, COUNT(*) AS n FROM invoices GROUP BY status")
    }
    totals = store.query_one(
        "SELECT COALESCE(SUM(total_cents - paid_cents - credited_cents), 0) AS outstanding,"
        " COALESCE(SUM(CASE WHEN status = 'overdue'"
        " THEN total_cents - paid_cents - credited_cents ELSE 0 END), 0) AS overdue"
        " FROM invoices WHERE status IN ('issued', 'part_paid', 'overdue')"
    )
    payments = {
        str(row["status"]): int(str(row["n"]))
        for row in store.query("SELECT status, COUNT(*) AS n FROM payments GROUP BY status")
    }
    credit = store.query_one(
        "SELECT COALESCE(SUM(amount_cents - applied_cents), 0) AS remaining FROM credit_notes"
    )
    prices = store.query_one(
        "SELECT COUNT(DISTINCT code) AS codes FROM price_list WHERE active = 1"
    )
    return {
        "invoices_by_status": by_status,
        "outstanding_cents": int(str(totals["outstanding"])) if totals else 0,
        "overdue_cents": int(str(totals["overdue"])) if totals else 0,
        "payments_by_status": payments,
        "credit_remaining_cents": int(str(credit["remaining"])) if credit else 0,
        "active_price_codes": int(str(prices["codes"])) if prices else 0,
    }


_SETTING_LIMITS = {
    "billing_terms_days": (0, 365),
    "billing_late_fee_bp": (0, 10000),
    "billing_late_fee_cap_cents": (0, 100_000_000_00),
}


def set_billing_setting(store: Store, *, actor: str, key: str, value: int) -> dict[str, object]:
    """Configure one allow-listed billing setting, audited."""
    who = require_actor(actor)
    if key not in _SETTING_LIMITS:
        raise ValidationError(
            f"setting must be one of {', '.join(sorted(_SETTING_LIMITS))}", detail=key
        )
    low, high = _SETTING_LIMITS[key]
    clean = require_int(value, key, minimum=low, maximum=high)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at, updated_by) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value,"
            " updated_at = excluded.updated_at, updated_by = excluded.updated_by",
            (key, str(clean), stamp, who),
        )
        audit(conn, who, "billing.setting.set", "settings", key, {"value": clean}, stamp)
    return {"key": key, "value": clean}


def billing_settings(store: Store) -> dict[str, object]:
    """Current billing settings; unset keys are explicit ``None``."""
    return {key: setting_int(store.conn, key) for key in sorted(_SETTING_LIMITS)}


def billing_health(store: Store) -> dict[str, object]:
    """Health summary: overdue money warns, outstanding is detail."""
    table = store.query_one(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'invoices'"
    )
    if table is None:
        return {
            "status": "warn",
            "detail": "invoices table missing; run init",
            "metrics": {"error": "not migrated"},
        }
    metrics = billing_metrics(store)
    overdue = int(str(metrics["overdue_cents"]))
    detail = (
        f"outstanding {metrics['outstanding_cents']} USD cents, "
        f"overdue {overdue} USD cents, "
        f"credit remaining {metrics['credit_remaining_cents']} USD cents"
    )
    return {"status": "warn" if overdue else "ok", "detail": detail, "metrics": metrics}
