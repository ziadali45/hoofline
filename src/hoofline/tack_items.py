"""Tack items: create, show, list, condition and lifecycle moves.

Yard-owned when ``owner_ref`` is null, else that owner's item,
assignable only to their horses. New items start ``stored`` (or
``repair``); ``retired``/``lost`` are terminal, loss needs a note,
and nothing is hard-deleted. See ``docs/tack.md``.
"""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.records import (
    Page,
    choice_filters,
    new_reference,
    page_of,
    paged,
    total,
    utc_now_iso,
    where_of,
)
from hoofline.store import Store
from hoofline.tack_common import (
    CONDITIONS,
    KINDS,
    STATUSES,
    TERMINAL_STATUSES,
    TRANSITIONS,
    active_loan,
    check_transition,
    fetch_ref,
    item_view,
)
from hoofline.tack_common import audit as record_audit
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
    require_text,
)


def add_item(
    store: Store,
    *,
    actor: str,
    kind: str,
    name: str,
    size: str | None,
    owner_ref: str | None,
    condition: str,
    purchase_cents: int,
    purchased_on: str,
) -> dict[str, object]:
    """Create a stored (or repair) item with a fresh ``TAC-`` ref."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", KINDS)
    clean_name = require_text(name, "name", max_length=120)
    clean_size = optional_text(size, "size", max_length=40)
    clean_condition = require_choice(condition, "condition", CONDITIONS)
    purchase = require_money_cents(purchase_cents, "purchase_cents")
    bought = parse_iso_date(purchased_on, "purchased_on")
    status = "repair" if clean_condition == "repair" else "stored"
    stamp = utc_now_iso()
    with store.transaction() as conn:
        owner_id = None
        if owner_ref is not None:
            owner = fetch_ref(conn, "owner", owner_ref)
            if owner["status"] == "archived":
                raise ConflictError("archived owner cannot own tack", detail=str(owner["ref"]))
            owner_id = int(str(owner["id"]))
        ref = new_reference("TAC")
        conn.execute(
            "INSERT INTO tack_items (ref, kind, name, size, owner_id, condition, status,"
            " purchase_cents, purchased_on, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ref,
                clean_kind,
                clean_name,
                clean_size,
                owner_id,
                clean_condition,
                status,
                purchase,
                bought,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        record_audit(
            conn,
            who,
            "tack.add",
            ref,
            {
                "kind": clean_kind,
                "condition": clean_condition,
                "status": status,
                "purchase_cents": purchase,
                "owner_ref": owner_ref,
            },
            stamp,
        )
        row = fetch_ref(conn, "tack item", ref)
        return item_view(conn, row)


def get_item(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return item_view(conn, fetch_ref(conn, "tack item", ref))


_SORTS = {
    "ref": "t.ref",
    "name": "t.name",
    "kind": "t.kind",
    "status": "t.status",
    "condition": "t.condition",
    "purchased_on": "t.purchased_on",
    "purchase_cents": "t.purchase_cents",
}


def list_items(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    status: str | None = None,
    kind: str | None = None,
    condition: str | None = None,
    owner_ref: str | None = None,
    yard_owned: bool = False,
) -> dict[str, object]:
    """Paged items; exact filters, allow-list sort, owner by ref.

    ``yard_owned`` and ``owner_ref`` are mutually exclusive ways to
    say whose items to list; passing both is a validation error
    via the conflict check below, never a silent precedence.
    """
    clauses, params = choice_filters(
        (
            ("t.status", status, STATUSES),
            ("t.kind", kind, KINDS),
            ("t.condition", condition, CONDITIONS),
        )
    )
    if yard_owned and owner_ref is not None:
        raise ConflictError("yard_owned and owner_ref are mutually exclusive")
    if yard_owned:
        clauses.append("t.owner_id IS NULL")
    if owner_ref is not None:
        clauses.append("o.ref = ?")
        params.append(require_text(owner_ref, "owner ref", max_length=20))
    from_where = f"tack_items t LEFT JOIN owners o ON o.id = t.owner_id{where_of(clauses)}"
    rows = paged(
        store,
        select="SELECT t.*",
        from_where=from_where,
        params=tuple(params),
        order="t.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, from_where, tuple(params))
    with store.transaction() as conn:
        items = [item_view(conn, row) for row in rows]
    return page_of(items, count, page)


def set_status(
    store: Store, *, actor: str, ref: str, status: str, note: str | None = None
) -> dict[str, object]:
    """Move stored/repair/retired/lost; assign/unassign own ``in_use``.

    ``lost`` requires a note, other moves must not carry one, and
    an assigned or loaned item cannot change status here.
    """
    who = require_actor(actor)
    target = require_choice(status, "status", STATUSES)
    clean_note = optional_text(note, "note", max_length=500)
    if target == "lost" and clean_note is None:
        raise ConflictError("lost item requires a note", detail=ref)
    if target != "lost" and clean_note is not None:
        raise ConflictError("note is only for marking an item lost", detail=ref)
    if target == "in_use":
        raise ConflictError("assign the item to a horse to move it in use", detail=ref)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "tack item", ref)
        check_transition(TRANSITIONS, "tack item", str(row["status"]), target)
        if row["status"] == "in_use":
            raise ConflictError("unassign the item before changing status", detail=ref)
        if active_loan(conn, row["id"]) is not None:
            raise ConflictError("item is out on loan", detail=ref)
        condition = (
            "repair"
            if target == "repair"
            else ("worn" if row["condition"] == "repair" else str(row["condition"]))
        )
        conn.execute(
            "UPDATE tack_items SET status = ?, condition = ?, status_note = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (target, condition, clean_note, stamp, who, row["id"]),
        )
        record_audit(
            conn,
            who,
            f"tack.{target}",
            str(row["ref"]),
            {"from": row["status"], "note": clean_note},
            stamp,
        )
        return item_view(conn, fetch_ref(conn, "tack item", ref))


def set_condition(store: Store, *, actor: str, ref: str, condition: str) -> dict[str, object]:
    """Record condition; ``repair`` parks the item, leaving it stores it.

    A worn saddle can be regraded while in use, but sending an
    assigned or loaned item to repair is refused: unassign or
    return it first so the horse/borrower is never stranded.
    """
    who = require_actor(actor)
    target = require_choice(condition, "condition", CONDITIONS)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "tack item", ref)
        if row["status"] in TERMINAL_STATUSES:
            raise ConflictError(f"{row['status']} item condition is frozen", detail=ref)
        if target == "repair" and row["status"] == "in_use":
            raise ConflictError("unassign the item before repair", detail=ref)
        if target == "repair" and active_loan(conn, row["id"]) is not None:
            raise ConflictError("item is out on loan", detail=ref)
        status = (
            "repair"
            if target == "repair"
            else ("stored" if row["status"] == "repair" else str(row["status"]))
        )
        conn.execute(
            "UPDATE tack_items SET condition = ?, status = ?, updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (target, status, stamp, who, row["id"]),
        )
        record_audit(
            conn,
            who,
            "tack.condition",
            str(row["ref"]),
            {"from": row["condition"], "to": target, "status": status},
            stamp,
        )
        return item_view(conn, fetch_ref(conn, "tack item", ref))
