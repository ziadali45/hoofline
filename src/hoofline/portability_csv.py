"""CSV importers for owners and horses (migration 102).

Headers must match exactly -- a renamed column is an error, never
a guess. Every row is validated before anything is inserted: one
bad row fails the whole file (recorded as a failed import run with
line numbers) and inserts nothing. Rows whose ref or email already
exists are skipped, so re-running a file is idempotent. Blank
``ref`` allocates a fresh reference; blank optional fields stay
empty. Owners import as prospect/active, horses as
expected/resident -- later lifecycle moves stay explicit commands.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path

from hoofline.errors import HooflineError, ValidationError
from hoofline.horses import INITIAL_STATUSES as HORSE_INITIAL
from hoofline.owners import ADD_STATUSES as OWNER_INITIAL
from hoofline.portability_common import (
    ENTITY_TABLES,
    MAX_CSV_ROWS,
    import_view,
    read_limited,
    record_failed_import,
    record_import,
    sha256_bytes,
    stamp,
)
from hoofline.portability_rows import (
    existing_by_ref,
    insert_imported,
    validate_horse_row,
    validate_owner_row,
)
from hoofline.portability_search import index_row
from hoofline.store import Store
from hoofline.validation import require_actor

Row = dict[str, object]
OWNER_COLUMNS = ("ref", "kind", "display_name", "legal_name", "email",
                 "phone", "status")
HORSE_COLUMNS = ("ref", "name", "breed", "sex", "birth_date", "colour",
                 "height_cm", "status")



def _read_csv(path: Path, columns: tuple[str, ...]) -> tuple[list[tuple[int, Row]], str]:
    """``(line, row)`` pairs plus the file checksum; header is exact."""
    data = read_limited(path, "csv")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError("csv file must be UTF-8", detail=str(exc)) from None
    reader = csv.DictReader(io.StringIO(text))
    if tuple(reader.fieldnames or ()) != columns:
        raise ValidationError(
            "csv header must be exactly " + ",".join(columns),
            detail=",".join(reader.fieldnames or ()))
    rows: list[tuple[int, Row]] = []
    for line, raw in enumerate(reader, start=2):
        if None in raw or any(value is None for value in raw.values()):
            raise ValidationError("csv row has wrong column count",
                                  detail=f"line {line}")
        cleaned: Row = {key: (value.strip() or None)
                        for key, value in raw.items() if key is not None}
        if all(value is None for value in cleaned.values()):
            continue
        rows.append((line, cleaned))
    if len(rows) > MAX_CSV_ROWS:
        raise ValidationError("csv file has too many rows",
                              detail=f"{len(rows)} rows, max {MAX_CSV_ROWS}")
    return rows, sha256_bytes(data)


def _validate_rows(rows: list[tuple[int, Row]], entity: str,
                   today: date | None) -> tuple[list[tuple[int, Row]], list[Row]]:
    """Validate every row; returns clean rows and line errors."""
    clean: list[tuple[int, Row]] = []
    errors: list[Row] = []
    seen_refs: set[str] = set()
    seen_emails: set[str] = set()
    for line, row in rows:
        try:
            if entity == "horse" and row.get("height_cm") is not None:
                try:
                    row = {**row, "height_cm": int(str(row["height_cm"]))}
                except ValueError:
                    raise ValidationError(
                        "height_cm must be an integer",
                        detail=str(row["height_cm"])) from None
            fields = (
                validate_owner_row(row, statuses=OWNER_INITIAL, ref_required=False)
                if entity == "owner" else
                validate_horse_row(row, statuses=HORSE_INITIAL,
                                   ref_required=False, today=today))
            ref, email = fields.get("ref"), fields.get("email")
            if ref and str(ref) in seen_refs:
                raise ValidationError("duplicate ref in file", detail=str(ref))
            if email and str(email) in seen_emails:
                raise ValidationError("duplicate email in file", detail=str(email))
            if ref:
                seen_refs.add(str(ref))
            if email:
                seen_emails.add(str(email))
            clean.append((line, fields))
        except HooflineError as exc:
            errors.append({"line": line, "error": exc.message,
                            "detail": exc.detail})
    return clean, errors


def _import_csv(store: Store, *, actor: str, path: Path, entity: str,
                dry_run: bool, at: str | None, today: date | None) -> Row:
    who, when = require_actor(actor), stamp(at)
    columns = OWNER_COLUMNS if entity == "owner" else HORSE_COLUMNS
    table = ENTITY_TABLES[entity]
    source = f"csv_{table}"
    rows, checksum = _read_csv(path, columns)
    clean, errors = _validate_rows(rows, entity, today)
    if errors:
        with store.transaction() as conn:
            record_failed_import(
                conn, actor=who, at=when, source=source, file_name=path.name,
                checksum=checksum, total=len(rows), failed=len(errors),
                detail={"errors": errors})
        first = errors[0]
        raise ValidationError(
            f"csv import failed: {len(errors)} bad row(s), nothing inserted",
            detail=f"line {first['line']}: {first['error']}")
    created: list[str] = []
    skipped: list[str] = []
    with store.transaction() as conn:
        for _line, fields in clean:
            existing = existing_by_ref(conn, table, fields.get("ref"))
            if existing is None and entity == "owner" and fields.get("email"):
                clash = conn.execute(
                    "SELECT ref FROM owners WHERE email = ?",
                    (fields["email"],)).fetchone()
                existing = {"ref": clash[0]} if clash else None
            if existing is None and entity == "horse" and not fields.get("ref"):
                # Blank-ref horses dedupe on full identity, so
                # re-running a file never creates a second Clover.
                clash = conn.execute(
                    "SELECT ref FROM horses WHERE name = ? AND breed = ?"
                    " AND sex = ? AND birth_date = ? AND colour = ?"
                    " AND height_cm = ?",
                    (fields["name"], fields["breed"], fields["sex"],
                     fields["birth_date"], fields["colour"],
                     fields["height_cm"])).fetchone()
                existing = {"ref": clash[0]} if clash else None
            if existing is not None:
                skipped.append(str(existing["ref"]))
                continue
            if dry_run:
                created.append(str(fields.get("ref") or "(new)"))
                continue
            inserted = insert_imported(conn, table, fields, who, when)
            index_row(conn, entity, inserted, who, when)
            created.append(str(inserted["ref"]))
        detail: Row = {"created_refs": created, "skipped_refs": skipped,
                       "errors": []}
        run = record_import(
            conn, actor=who, at=when, source=source,
            status="preview" if dry_run else "applied",
            file_name=path.name, checksum=checksum,
            counts=(len(rows), len(created), len(skipped), 0), detail=detail)
    return {**import_view(run), "created_refs": created,
            "skipped_refs": skipped, "errors": []}



def import_owners_csv(store: Store, *, actor: str, path: Path,
                      dry_run: bool = False, at: str | None = None) -> Row:
    """Import owners from CSV; see module docstring for the rules."""
    return _import_csv(store, actor=actor, path=path, entity="owner",
                       dry_run=dry_run, at=at, today=None)


def import_horses_csv(store: Store, *, actor: str, path: Path,
                      dry_run: bool = False, at: str | None = None,
                      today: date | None = None) -> Row:
    """Import horses from CSV; see module docstring for the rules."""
    return _import_csv(store, actor=actor, path=path, entity="horse",
                       dry_run=dry_run, at=at, today=today)
