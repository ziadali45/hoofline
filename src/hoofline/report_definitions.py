"""Saved report definitions (migration 90): set, show, list, archive."""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.records import (
    Page,
    check_transition,
    choice_filters,
    filtered_page,
    new_reference,
    stamp,
)
from hoofline.report_common import (
    KINDS,
    STATUSES,
    audit,
    definition_view,
    fetch_definition,
    kind_of,
    params_json,
    report_code,
)
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_choice, require_text


def set_definition(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    kind: str,
    description: str | None = None,
    params: dict[str, object] | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Create or replace definition ``code``; archived ones refuse edits."""
    who, clean, moment = require_actor(actor), report_code(code), stamp(at)
    clean_name = require_text(name, "name", max_length=120)
    clean_kind = kind_of(kind)
    note = optional_text(description, "description", max_length=300)
    encoded = params_json(params)
    with store.transaction() as conn:
        row = conn.execute("SELECT * FROM report_definitions WHERE code = ?", (clean,)).fetchone()
        if row is not None and row["status"] == "archived":
            raise ConflictError("archived report definition cannot be edited", detail=clean)
        if row is None:
            conn.execute(
                "INSERT INTO report_definitions (ref, code, name, kind, description,"
                " params_json, status, created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
                (
                    new_reference("RPT"),
                    clean,
                    clean_name,
                    clean_kind,
                    note,
                    encoded,
                    moment,
                    who,
                    moment,
                    who,
                ),
            )
            action = "report.definition.create"
        else:
            conn.execute(
                "UPDATE report_definitions SET name = ?, kind = ?, description = ?,"
                " params_json = ?, updated_at = ?, updated_by = ? WHERE code = ?",
                (clean_name, clean_kind, note, encoded, moment, who, clean),
            )
            action = "report.definition.update"
        audit(conn, who, action, clean, {"kind": clean_kind, "name": clean_name}, moment)
        return definition_view(fetch_definition(conn, clean))


def get_definition(store: Store, code: str) -> dict[str, object]:
    with store.transaction() as conn:
        return definition_view(fetch_definition(conn, code))


_TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("archived",), "archived": ("active",)}
_SORTS = {"code": "code", "kind": "kind", "name": "name", "created_at": "created_at"}


def list_definitions(
    store: Store,
    *,
    page: Page,
    sort: str = "code",
    kind: str | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """Paged definitions; exact kind/status filters, allow-list sort."""
    clauses, params = choice_filters((("kind", kind, KINDS), ("status", status, STATUSES)))
    return filtered_page(
        store,
        table="report_definitions",
        clauses=clauses,
        params=params,
        page=page,
        sort=sort,
        sorts=_SORTS,
        view=definition_view,
    )


def set_definition_status(
    store: Store, *, actor: str, code: str, status: str, at: str | None = None
) -> dict[str, object]:
    """Archive/reactivate; archiving never deletes the definition's runs."""
    who, clean, moment = require_actor(actor), report_code(code), stamp(at)
    status = require_choice(status, "status", STATUSES)
    with store.transaction() as conn:
        row = fetch_definition(conn, clean)
        check_transition(_TRANSITIONS, "report definition", str(row["status"]), status)
        conn.execute(
            "UPDATE report_definitions SET status = ?, updated_at = ?,"
            " updated_by = ? WHERE code = ?",
            (status, moment, who, clean),
        )
        audit(
            conn,
            who,
            f"report.definition.{status}",
            clean,
            {"from": row["status"], "to": status},
            moment,
        )
        return definition_view(fetch_definition(conn, clean))
