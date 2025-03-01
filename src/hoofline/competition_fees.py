"""Entry fees (migration 69) and their billing link.

One fee row per entry: snapshot, owner, refund bp/cents, and the
invoice it was billed on. Linking never invents an invoice: it
must exist, belong to the same owner, and not be void."""

from __future__ import annotations

import sqlite3

from hoofline.competition_common import audit, fee_view, fetch_ref
from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor


def competition_fees(store: Store, *, competition_ref: str) -> dict[str, object]:
    """Fee totals per class and overall, all in USD cents."""
    with store.transaction() as conn:
        competition = fetch_ref(conn, "competition", competition_ref)
    rows = store.query(
        "SELECT c.code, COUNT(f.id) AS entries,"
        " COALESCE(SUM(f.amount_cents), 0) AS gross_cents,"
        " COALESCE(SUM(f.refund_cents), 0) AS refund_cents,"
        " COALESCE(SUM(f.amount_cents - f.refund_cents), 0) AS net_cents,"
        " SUM(CASE WHEN f.invoice_id IS NOT NULL THEN 1 ELSE 0 END) AS invoiced"
        " FROM competition_classes c"
        " LEFT JOIN competition_entries e ON e.class_id = c.id"
        " LEFT JOIN entry_fees f ON f.entry_id = e.id"
        " WHERE c.competition_id = ? GROUP BY c.id, c.code ORDER BY c.code",
        (competition["id"],),
    )
    classes = [
        {
            "class_code": str(row["code"]),
            "entries": int(str(row["entries"])),
            "gross_cents": int(str(row["gross_cents"])),
            "refund_cents": int(str(row["refund_cents"])),
            "net_cents": int(str(row["net_cents"])),
            "invoiced": int(str(row["invoiced"] or 0)),
        }
        for row in rows
    ]
    prizes = store.query_one(
        "SELECT COALESCE(SUM(r.prize_cents), 0) AS s FROM competition_results r"
        " JOIN competition_classes c ON c.id = r.class_id WHERE c.competition_id = ?",
        (competition["id"],),
    )
    totals = {
        key: sum(int(str(c[key])) for c in classes)
        for key in ("entries", "gross_cents", "refund_cents", "net_cents")
    }
    return {
        "competition_ref": str(competition["ref"]),
        "status": str(competition["status"]),
        "classes": classes,
        **totals,
        "prize_cents": int(str(prizes["s"])) if prizes else 0,
    }


def _fee_row(conn: sqlite3.Connection, entry: dict[str, object]) -> dict[str, object]:
    """The one fee lookup, by entry; missing fee is a loud error."""
    row = conn.execute("SELECT * FROM entry_fees WHERE entry_id = ?", (entry["id"],)).fetchone()
    if row is None:
        raise NotFoundError("entry has no fee row", detail=str(entry["ref"]))
    return dict(row)


def get_entry_fee(store: Store, *, entry_ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        entry = fetch_ref(conn, "entry", entry_ref)
        fee = _fee_row(conn, entry)
    view = fee_view(fee)
    view["entry_ref"] = str(entry["ref"])
    return view


def link_entry_invoice(
    store: Store, *, actor: str, entry_ref: str, invoice_ref: str
) -> dict[str, object]:
    """Bill an entry fee on an existing invoice of the same owner."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        entry = fetch_ref(conn, "entry", entry_ref)
        fee = _fee_row(conn, entry)
        invoice = fetch_ref(conn, "invoice", invoice_ref)
        if int(str(invoice["owner_id"])) != int(str(fee["owner_id"])):
            raise ConflictError("invoice belongs to a different owner", detail=invoice_ref)
        if invoice["status"] == "void":
            raise ConflictError("cannot bill on a void invoice", detail=invoice_ref)
        if fee["invoice_id"] is not None and int(str(fee["invoice_id"])) != int(
            str(invoice["id"])
        ):
            raise ConflictError("entry fee already billed on another invoice", detail=entry_ref)
        if fee["status"] == "refunded":
            raise ConflictError("fully refunded fee cannot be billed", detail=entry_ref)
        conn.execute(
            "UPDATE entry_fees SET invoice_id = ?, status = 'invoiced',"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (invoice["id"], stamp, who, fee["id"]),
        )
        audit(conn, who, "competition.fee_invoice", entry_ref, {"invoice": invoice_ref}, stamp)
    return get_entry_fee(store, entry_ref=entry_ref)
