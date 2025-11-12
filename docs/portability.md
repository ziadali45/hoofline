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

## CSV importers

`data import-owners owners.csv --actor jo` and
`data import-horses horses.csv --actor jo` require exact
headers; a renamed column is an error, never a guess:

```csv
ref,kind,display_name,legal_name,email,phone,status
,person,Pat Lane,,pat@example.com,+441111111111,active
ref,name,breed,sex,birth_date,colour,height_cm,status
,Clover,Welsh,mare,2019-03-02,grey,138,resident
```

Blank `ref` allocates a fresh reference; blank optional
fields stay empty. Owners import only as `prospect`/`active`
and horses only as `expected`/`resident` -- later lifecycle
moves stay explicit commands. Every row is validated before
anything is inserted: one bad row fails the whole file,
inserts nothing, records a `failed` import run with line
numbers, and exits 2. Rows whose ref or email already exists
are skipped (horses without a ref match on name + birth
date), so re-running a file is idempotent. `--dry-run`
previews without inserting. Files are capped at 64 MiB and
10,000 rows.

## Backup and restore

`data backup --actor jo --out yard-backup.db` uses the SQLite
online-backup API (never a raw copy of a live WAL database),
verifies the result, and records a `BAK-` row with its
SHA-256 checksum, byte count, and schema version.
`data verify-backup FILE` opens a file read-only and checks
integrity, foreign keys, and the Hoofline schema registry.
`data restore FILE --actor jo --to restored.db` verifies the
backup, refuses an existing target unless `--force` is
explicit, never targets the open database or the backup
itself, verifies the restored file, and records the restore.
`data backups` and `data backup-record REF` list and show
records.

## Search index

`data search-rebuild --actor jo` replaces the index from
current owners and horses in one transaction. Entries hold
normalized lowercase tokens from ref, name, breed, colour,
email, phone, and status, so `data search "sam reed"` is a
token-AND match and an exact ref ranks first. `--type
owner|horse` filters, and paging/sorting follow the usual
allow-list rules. Imports upsert the rows they create; rows
changed outside portability make the index stale, which
health reports as a warning with the missing count until the
next rebuild. Entries pointing at deleted rows are an error.

## Health and metrics

The `portability` health check errors on broken invariants
(bundle sections not summing to their bundle, import counts
not summing, malformed checksums, stale search entries) and
warns while current owners/horses are unindexed.
`metrics.portability` in the health report and
`hoofline metrics` (`hoofline_portability_*`) carry bundle,
import, backup, and search counters. `data metrics` prints
the same counters directly, and `data imports` / `data import
REF` show recorded runs with their detail.
