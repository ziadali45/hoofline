# Arena bookings

Group 9 of the Hoofline build: migrations 50-54, the arena service
modules (`hoofline.arenas`, `hoofline.arena_bookings`,
`hoofline.arena_blocks`, `hoofline.arena_series`,
`hoofline.arena_report`, re-exported by the `hoofline.arena`
facade), and the `arena` CLI commands. Lessons can reserve an
arena too: `lesson book --arena ARE-...` links the lesson through
the `lesson_arena` table (migration 51; a `lessons.arena_id`
column would be dropped by the integrity block's table rebuild
at migration 89, whose checksum is already shipped).

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 50 | `arenas` | Arenas (`ARE-` refs): surface, indoor flag, horse capacity, `active\|maintenance\|retired` |
| 51 | `arena_bookings` | Bookings (`ABK-` refs) with fee/tax snapshots and hold expiry; plus `lesson_arena` |
| 52 | `arena_blocks` | Blocks (`BLK-` refs): maintenance, event, closure intervals |
| 53 | `booking_series` | Weekly series (`SER-` refs) materializing confirmed bookings |
| 54 | `arena_rates` | Hourly rate in USD cents plus tax bp per arena and purpose |

Money is integer USD cents and tax is integer basis points; no
floats touch either. Nothing is silently clamped, defaulted, or
skipped: invalid input raises a typed error (validation 2, not
found 3, conflict 4). `arena_bookings.series_id` is a plain
integer because series land in migration 53, after bookings in
51; the service validates it inside the booking transaction.
Owners, arenas, and lessons carry real foreign keys.

## Booking rules

- A booking names an arena, an owner, a half-open interval
  `[starts_at, ends_at)` of 15-720 whole minutes, a purpose
  (`lesson|schooling|clinic|event`), and a rider count. Only
  active arenas take bookings, and archived owners cannot book.
- Overlap is checked across live bookings (`held`, `confirmed`,
  `completed`), active blocks, and lessons linked to the arena,
  inside one `BEGIN IMMEDIATE` transaction. Touching endpoints
  do not conflict; cancelled and expired bookings free the slot.
- The fee is `round_half_up(hourly_cents * minutes / 60)` from
  the arena's rate for the purpose, with tax
  `round_half_up(fee_cents * tax_bp / 10000)`. Hourly rate, fee,
  and tax are snapshots: later rate changes never rewrite a
  booking. Booking a purpose with no rate set is a loud
  not-found error, never a silent zero fee.

- Capacity is advisory for schooling: an over-capacity schooling
  booking is accepted and its view carries
  `capacity_warning: true`. For lesson, clinic, and event
  purposes capacity is a hard cap and exceeding it conflicts.
  The same hard cap applies to riders on a lesson linked to an
  arena, including riders added later with `lesson add-rider`.

## Holds and lifecycle

Bookings move `held -> confirmed -> completed`,
`held|confirmed -> cancelled`, and `held -> expired`. A hold
expires 48 hours after creation: confirming at or after
`hold_expires_at` conflicts, and `arena sweep-holds` expires
every overdue hold (audited per booking, idempotent). Bookings
created with `--confirm`, and series bookings, start confirmed
with no hold. Terminal bookings stay queryable and are never
deleted. Arenas move `active <-> maintenance` and
`active|maintenance -> retired` (terminal); maintenance and
retired arenas take no new bookings, series, or lesson links,
and retired arenas take no rates or blocks either.

## Blocks and series

A block reserves the arena without an owner or fee for up to
seven days. Adding a block that overlaps a live booking,
another active block, or a linked lesson is a conflict, never a
silent override; cancelling a block frees its interval.

A series repeats weekly on one weekday (Monday is 0) at a UTC
`HH:MM` start time between `from_date` and `to_date` inclusive,
materializing individual confirmed bookings (at most 260
occurrences). Creation is atomic: without `--skip-conflicts`
any conflicting occurrence rolls the whole series back; with
it, conflicting dates are skipped and each is reported in the
`skipped` list with its conflict (`booking:ABK-...`,
`block:BLK-...`, or `lesson:LES-...`), never silently.
Cancelling a series cancels its held/confirmed bookings and
keeps completed history.

## CLI

Global flags come before the subcommand. Every command supports
`--json`; text output mirrors the JSON fields exactly, with
money in USD cents in both. Mutations require a non-blank
`--actor`. List commands take `--limit/--offset/--sort` with an
allow-list of sort fields. `arena list` lists arenas;
`arena bookings` lists bookings and `arena booking REF` shows
one.

```bash
hoofline --db yard.db arena add --actor jo --name "Indoor School" \
  --surface sand --indoor --capacity-horses 4
hoofline --db yard.db arena rate set --actor jo --arena ARE-ABC123 \
  --purpose schooling --hourly-cents 2000 --tax-bp 1000
hoofline --db yard.db arena book --actor jo --arena ARE-ABC123 \
  --owner OWN-ABC123 --starts-at 2027-01-10T10:00:00Z \
  --ends-at 2027-01-10T11:30:00Z --purpose schooling --riders 2
hoofline --db yard.db arena confirm ABK-ABC123 --actor jo
hoofline --db yard.db arena block add --actor jo --arena ARE-ABC123 \
  --starts-at 2027-01-11T09:00:00Z --ends-at 2027-01-11T12:00:00Z \
  --kind maintenance --reason "surface levelling"
hoofline --db yard.db arena series create --actor jo \
  --arena ARE-ABC123 --owner OWN-ABC123 --purpose schooling \
  --weekday 0 --start-time 10:00 --duration-min 60 \
  --from 2027-01-04 --to 2027-01-25 --riders 2 --skip-conflicts
hoofline --db yard.db arena timetable --arena ARE-ABC123 \
  --date 2027-01-10
hoofline --db yard.db arena sweep-holds --actor jo
hoofline --db yard.db --json arena metrics
```

The timetable merges live bookings, active blocks, and linked
lessons overlapping one UTC date, ordered by start time.
Health reporting includes an `arena` check (overlapping live
use or hard-capacity violations are an error; holds past their
48h expiry awaiting a sweep are a warning) and a
`metrics.arena` block in the JSON health report, exported by
`hoofline metrics` as `hoofline_arena_*` gauges.
