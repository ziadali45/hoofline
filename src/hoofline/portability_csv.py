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
    MAX_CSV_ROWS,
    import_view,
    read_limited,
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
