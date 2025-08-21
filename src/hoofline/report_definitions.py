"""Saved report definitions (migration 90): set, show, list, archive."""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.records import new_reference, stamp
from hoofline.report_common import (
    audit,
    definition_view,
    fetch_definition,
    kind_of,
    params_json,
    report_code,
)
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_text


def set_definition(store: Store, *, actor: str, code: str, name: str, kind: str,
                   description: str | None = None, params: dict[str, object] | None = None,
                   at: str | None = None) -> dict[str, object]:
    """Create or replace definition ``code``; archived ones refuse edits."""
    who, clean, moment = require_actor(actor), report_code(code), stamp(at)
    clean_name = require_text(name, "name", max_length=120)
    clean_kind = kind_of(kind)
    note = optional_text(description, "description", max_length=300)
    encoded = params_json(params)
    with store.transaction() as conn:
        row = conn.execute("SELECT * FROM report_definitions WHERE code = ?",
                           (clean,)).fetchone()
        if row is not None and row["status"] == "archived":
            raise ConflictError("archived report definition cannot be edited", detail=clean)
        if row is None:
            conn.execute(
                "INSERT INTO report_definitions (ref, code, name, kind, description,"
                " params_json, status, created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
                (new_reference("RPT"), clean, clean_name, clean_kind, note, encoded,
                 moment, who, moment, who))
            action = "report.definition.create"
        else:
            conn.execute(
                "UPDATE report_definitions SET name = ?, kind = ?, description = ?,"
                " params_json = ?, updated_at = ?, updated_by = ? WHERE code = ?",
                (clean_name, clean_kind, note, encoded, moment, who, clean))
            action = "report.definition.update"
        audit(conn, who, action, clean, {"kind": clean_kind, "name": clean_name}, moment)
        return definition_view(fetch_definition(conn, clean))


def get_definition(store: Store, code: str) -> dict[str, object]:
    with store.transaction() as conn:
        return definition_view(fetch_definition(conn, code))
