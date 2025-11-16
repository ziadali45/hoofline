# Data portability

Migrations 100-104 add export/import bundles, CSV importers,
backup/restore, and a search index over owners and horses. Every
operation names its actor, runs in a `BEGIN IMMEDIATE`
transaction, and audits in the same commit. Files land at `0600`
and are never overwritten silently.

## Export bundles

`hoofline data export --actor jo --kind yard --out yard.json`
writes one canonical-JSON bundle (`--kind owners|horses|yard`).
The file carries a header (format, version, kind, schema
version, exporter), the owner/horse rows without their local
ids, a manifest with each section's row count and SHA-256
checksum, and an overall checksum over kind plus sections.
The bundle is recorded as an `EXP-` row with one manifest row
per section; `data bundles` lists them and `data bundle REF`
shows one with its sections.

`data verify-bundle yard.json` recomputes every section
checksum and the overall checksum from the rows themselves.
Any tampering, truncation, wrong format/version, or manifest
mismatch is a typed validation error (exit 2); a missing file
is exit 3.

## Import bundles

`data import-bundle yard.json --actor jo` verifies first, then
imports in one transaction. Refs are preserved, original
attribution is kept, and created rows enter the search index.
Rows already present unchanged are skipped, so re-importing
the same bundle creates nothing twice. A row whose ref exists
with different fields, or whose email belongs to another
owner, is reported in `failed` and skipped; with
`--on-conflict fail` the first such row rolls the whole import
back. Either way an `IMP-` import run records
created/skipped/failed counts (always summing to the rows
seen) plus the ref lists. `--dry-run` records a `preview` run
and inserts nothing.
