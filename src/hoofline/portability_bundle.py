"""Export/import bundles with per-section checksums (100-102).

A bundle is one canonical-JSON file: header, rows without local
ids, per-section manifest (count + SHA-256), overall checksum.
Import preserves refs, skips unchanged rows, reports conflicts.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from hoofline.errors import ConflictError, ValidationError
from hoofline.portability_common import (
    BUNDLE_FORMAT,
    BUNDLE_VERSION,
    KINDS,
    SECTIONS,
    audit,
    bundle_view,
    canonical_json,
    fetch,
    import_view,
    read_limited,
    record_failed_import,
    record_import,
    section_view,
    sha256_bytes,
    sha256_text,
    stamp,
    write_atomic,
)
from hoofline.portability_rows import (
    HORSE_FIELDS,
    OWNER_FIELDS,
    existing_by_ref,
    insert_imported,
    same_fields,
    validate_horse_row,
    validate_owner_row,
)
from hoofline.portability_search import index_row
from hoofline.records import insert_meta_row, unique_ref
from hoofline.schema import SCHEMA_VERSION
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice

Row = dict[str, object]


def _section_rows(store: Store, section: str) -> list[Row]:
    rows = store.query(f"SELECT * FROM {section} ORDER BY ref")
    return [{key: value for key, value in row.items() if key != "id"} for row in rows]


def _manifest(sections: dict[str, list[Row]]) -> dict[str, Row]:
    return {
        name: {"row_count": len(rows), "checksum": sha256_text(canonical_json(rows))}
        for name, rows in sections.items()
    }


def _overall(kind: str, sections: dict[str, list[Row]]) -> str:
    return sha256_text(canonical_json({"kind": kind, "sections": sections}))


def export_bundle(
    store: Store, *, actor: str, kind: str, out_path: Path, at: str | None = None
) -> Row:
    """Write one bundle file and record it with its manifest."""
    who, when = require_actor(actor), stamp(at)
    clean_kind = require_choice(kind, "kind", KINDS)
    sections = {name: _section_rows(store, name) for name in SECTIONS[clean_kind]}
    manifest = _manifest(sections)
    payload: Row = {
        "format": BUNDLE_FORMAT,
        "version": BUNDLE_VERSION,
        "kind": clean_kind,
        "schema_version": SCHEMA_VERSION,
        "exported_at": when,
        "exported_by": who,
        "sections": sections,
        "manifest": manifest,
        "checksum": _overall(clean_kind, sections),
    }
    data = (canonical_json(payload) + "\n").encode("utf-8")
    write_atomic(out_path, data)
    row_count = sum(len(rows) for rows in sections.values())
    try:
        with store.transaction() as conn:
            ref = unique_ref(conn, "export_bundles", "EXP")
            bundle_id = insert_meta_row(
                conn,
                "export_bundles",
                {
                    "ref": ref,
                    "kind": clean_kind,
                    "status": "written",
                    "file_name": out_path.name,
                    "checksum": payload["checksum"],
                    "byte_count": len(data),
                    "row_count": row_count,
                    "schema_version": SCHEMA_VERSION,
                    "exported_at": when,
                    "exported_by": who,
                },
                who,
                at=when,
            )
            for name, entry in manifest.items():
                insert_meta_row(
                    conn,
                    "export_bundle_sections",
                    {
                        "bundle_id": bundle_id,
                        "section": name,
                        "row_count": entry["row_count"],
                        "checksum": entry["checksum"],
                    },
                    who,
                    at=when,
                )
            audit(conn, who, "data.export", ref, {"kind": clean_kind, "rows": row_count}, when)
            row = fetch(conn, "bundle", ref)
    except Exception:
        out_path.unlink(missing_ok=True)
        raise
    return {
        **bundle_view(row),
        "path": str(out_path),
        "sections": [section_view({"section": name, **entry}) for name, entry in manifest.items()],
    }


def _bad(detail: str) -> ValidationError:
    return ValidationError("invalid bundle", detail=detail)


def load_bundle(path: Path) -> Row:
    """Parse and checksum-verify one bundle file; typed errors only."""
    data = read_limited(path, "bundle")
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _bad(f"not UTF-8 JSON: {exc}") from None
    if not isinstance(payload, dict):
        raise _bad("top level must be an object")
    if payload.get("format") != BUNDLE_FORMAT:
        raise _bad(f"format must be {BUNDLE_FORMAT}")
    if payload.get("version") != BUNDLE_VERSION:
        raise _bad(f"unsupported bundle version {payload.get('version')!r}")
    kind = payload.get("kind")
    if kind not in KINDS:
        raise _bad(f"kind must be one of {', '.join(KINDS)}")
    sections, manifest = payload.get("sections"), payload.get("manifest")
    if not isinstance(sections, dict) or set(sections) != set(SECTIONS[str(kind)]):
        raise _bad("sections do not match bundle kind")
    if not isinstance(manifest, dict) or set(manifest) != set(sections):
        raise _bad("manifest does not match sections")
    for name, rows in sections.items():
        if not isinstance(rows, list) or not all(
            isinstance(row, dict) and isinstance(row.get("ref"), str) for row in rows
        ):
            raise _bad(f"section {name} must be rows with refs")
        entry = manifest[name]
        if not isinstance(entry, dict) or entry.get("row_count") != len(rows):
            raise _bad(f"manifest row_count mismatch in {name}")
        if entry.get("checksum") != sha256_text(canonical_json(rows)):
            raise ValidationError("bundle section checksum mismatch", detail=name)
    if payload.get("checksum") != _overall(str(kind), sections):
        raise ValidationError("bundle checksum mismatch", detail=str(path))
    payload["_file_checksum"] = sha256_bytes(data)
    payload["_byte_count"] = len(data)
    return payload


def verify_bundle(path: Path) -> Row:
    """Checksum report for one bundle file; reads only, no actor."""
    payload = load_bundle(path)
    return {
        "ok": True,
        "path": str(path),
        "kind": payload["kind"],
        "version": payload["version"],
        "schema_version": payload.get("schema_version"),
        "exported_at": payload.get("exported_at"),
        "exported_by": payload.get("exported_by"),
        "checksum": payload["checksum"],
        "sections": payload["manifest"],
        "file_checksum": payload["_file_checksum"],
        "byte_count": payload["_byte_count"],
    }


def _import_section(
    conn: sqlite3.Connection,
    section: str,
    rows: list[Row],
    *,
    actor: str,
    at: str,
    dry_run: bool,
    on_conflict: str,
) -> tuple[list[str], list[str], list[Row]]:
    """Import one section; returns created/skipped refs and failures."""
    validate = validate_owner_row if section == "owners" else validate_horse_row
    names, entity = (OWNER_FIELDS, "owner") if section == "owners" else (HORSE_FIELDS, "horse")
    created: list[str] = []
    skipped: list[str] = []
    failed: list[Row] = []
    seen: dict[str, Row] = {}
    for row in rows:
        ref = str(row["ref"])
        try:
            fields = validate(row)
        except ValidationError as exc:
            failed.append({"section": section, "ref": ref, "reason": exc.message})
            continue
        prior = seen.get(ref) or existing_by_ref(conn, section, ref)
        if section == "owners" and fields.get("email") and prior is None:
            clash = conn.execute(
                "SELECT * FROM owners WHERE email = ?", (fields["email"],)
            ).fetchone()
            prior = dict(clash) if clash else None
            if prior is not None and prior["ref"] != ref:
                reason = f"email belongs to {prior['ref']}"
                if on_conflict == "fail":
                    raise ConflictError("import conflict", detail=f"{ref}: {reason}")
                failed.append({"section": section, "ref": ref, "reason": reason})
                continue
        if prior is not None:
            if same_fields(prior, fields, names):
                skipped.append(ref)
            elif on_conflict == "fail":
                raise ConflictError("import conflict", detail=f"{ref} exists with different fields")
            else:
                failed.append(
                    {"section": section, "ref": ref, "reason": "exists with different fields"}
                )
            continue
        seen[ref] = fields
        created.append(ref)
        if not dry_run:
            inserted = insert_imported(conn, section, fields, actor, at, source=row)
            index_row(conn, entity, inserted, actor, at)
    return created, skipped, failed


def import_bundle(
    store: Store,
    *,
    actor: str,
    path: Path,
    dry_run: bool = False,
    on_conflict: str = "skip",
    at: str | None = None,
) -> Row:
    """Import one verified bundle; preview records without inserting.

    ``on_conflict='fail'`` rolls the whole import back on the first
    differing existing row and still records a failed run.
    """
    who, when = require_actor(actor), stamp(at)
    require_choice(on_conflict, "on_conflict", ("skip", "fail"))
    payload = load_bundle(path)
    sections = payload["sections"]
    if not isinstance(sections, dict):
        raise TypeError("sections must be a dict")
    total = sum(len(rows) for rows in sections.values())
    created: list[str] = []
    skipped: list[str] = []
    failed: list[Row] = []
    try:
        with store.transaction() as conn:
            for section in SECTIONS[str(payload["kind"])]:
                got = _import_section(
                    conn,
                    section,
                    sections[section],
                    actor=who,
                    at=when,
                    dry_run=dry_run,
                    on_conflict=on_conflict,
                )
                created += got[0]
                skipped += got[1]
                failed += got[2]
            status = (
                "preview"
                if dry_run
                else ("failed" if failed and not created and not skipped else "applied")
            )
            detail: Row = {
                "kind": payload["kind"],
                "created_refs": created,
                "skipped_refs": skipped,
                "failed": failed,
            }
            run = record_import(
                conn,
                actor=who,
                at=when,
                source="bundle",
                status=status,
                file_name=path.name,
                checksum=str(payload["_file_checksum"]),
                counts=(total, len(created), len(skipped), len(failed)),
                detail=detail,
            )
    except ConflictError as exc:
        with store.transaction() as conn:
            record_failed_import(
                conn,
                actor=who,
                at=when,
                source="bundle",
                file_name=path.name,
                checksum=str(payload["_file_checksum"]),
                total=total,
                failed=1 if total else 0,
                detail={"kind": payload["kind"], "conflict": exc.detail},
            )
        raise
    return {
        **import_view(run),
        "kind": payload["kind"],
        "created_refs": created,
        "skipped_refs": skipped,
        "failed": failed,
    }
