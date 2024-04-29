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
