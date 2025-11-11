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

