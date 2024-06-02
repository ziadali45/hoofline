# Horses and passports

Migrations 15-19 add horses, ownership shares, passports,
measurements, notes, and flags. Every mutation requires `--actor`,
validates loudly (nothing is clamped, defaulted, or skipped), binds
SQL parameters, and appends an audit entry in the same
`BEGIN IMMEDIATE` transaction. `--json` mirrors the text fields.

## Owner references

The owners block (migrations 10-14) is built in parallel and was not
on `main` when this block landed, so `horse_owners.owner_id` is a
plain positive integer with **no foreign key**. The service validates
owner ids and share arithmetic but never invents an owner row. The
merge that lands both blocks must add the `owners(id)` constraint in
a later migration and backfill-check existing share rows first.

## Lifecycle

```text
expected -> resident -> away -> resident
resident|away -> retired
any non-terminal -> deceased   (requires --on DATE and --note)
retired -> deceased
```

Only `resident` horses are bookable for contracts, lessons, and
turnout (`horses.ensure_bookable`). Deceased horses accept notes
only: updates, owner changes, passports, measurements, and flags are
conflicts (exit 4). Identity fields: sex `mare|gelding|stallion`,
birth date not in the future, height 80-220 cm. A horse is created
as `expected` or `resident`; the status is always explicit.

## Ownership shares

Shares are integer basis points and must sum to exactly 10,000 with
exactly one primary owner, on every change, in the same transaction.
There is no silent single-owner default: pass `10000` explicitly.

```bash
hoofline --db yard.db horse owner set-shares HRS-XXXXXX --actor mgr \
  --share 11:6000:primary --share 12:4000
```

`set-shares` replaces the whole set atomically and audits both the
previous and the new shares. Sums of 9999 or 10001, duplicate
owners, zero shares, and zero or multiple primaries are validation
errors (exit 2).

## Passports and microchips

One passport per horse. The microchip is exactly 15 digits and
unique across horses; the passport number is unique per issuer (the
same number under a different issuer is a different passport).
Expiry must not precede issue. `horse show` reports
`passport_warning`: `missing`, `expired`, `expires_soon` (expiry
within 30 days, inclusive), or `null`. Setting a passport replaces
the previous one and audits the new microchip and expiry; a clash
with another horse is a conflict naming the holding horse id.

```bash
hoofline --db yard.db horse passport set HRS-XXXXXX --actor mgr \
  --number GB-12345 --issuer Weatherbys --issued-on 2021-01-10 \
  --expires-on 2031-01-09 --microchip 981020031234567
hoofline --db yard.db --json horse passport show HRS-XXXXXX
```

## Measurements, flags, notes

Weight is integer kilograms times ten (`--weight-kg-x10 5125` is
512.5 kg); no float ever stores a weight. Condition score is the
1-9 integer scale. Measurement dates must not be in the future or
before the horse's birth date.

Flags (`isolation|medical|behaviour|feeding|other`) are soft state:
clearing stamps `cleared_at`/`cleared_by` and keeps the row, so flag
history survives. An identical active flag is a conflict; the same
flag may be raised again after clearing. Notes are append-only,
pinned notes list first, and notes remain allowed after retirement
or death.

## CLI reference

Global flags come first: `hoofline --db yard.db --json horse ...`.
List commands accept `--limit/--offset/--sort` (sort fields are
allow-listed; prefix `-` for descending).

| Command | Purpose |
| --- | --- |
| `horse add` | create as `expected` or `resident` |
| `horse show REF` | horse, owners, passport, flags, latest measurement |
| `horse list [--status S] [--search TEXT]` | paged list |
| `horse update REF` | identity fields, at least one |
| `horse arrive/away/return/retire REF` | lifecycle moves |
| `horse deceased REF --on DATE --note TEXT` | terminal move |
| `horse owner set-shares REF --share ID:BP[:primary]...` | replace shares |
| `horse passport set/show REF` | passport and microchip |
| `horse measure add/list REF` | weight x10 and condition 1-9 |
| `horse flag add/clear/list REF` | soft-state flags |
| `horse note add/list REF` | append-only notes, pinned first |
| `horse stats` | counts by status, passport risk, active flags |

`horse stats` also feeds the `horses` health check (a warning when
any expected/resident/away horse has a missing, expired, or
soon-expiring passport) and the metrics counters in `health --json`.
Money does not appear in this block; where later blocks charge for
horse services, amounts are integer USD cents.
