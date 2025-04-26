# Lessons and instructors

Group 8 of the Hoofline build: migrations 45-49, the lesson service
modules (`hoofline.instructors`, `hoofline.lesson_types`,
`hoofline.lessons`, `hoofline.lesson_lifecycle`,
`hoofline.lesson_packages`, `hoofline.lesson_report`, re-exported by
the `hoofline.lesson` facade), and the `instructor` / `lesson` CLI
commands.

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 45 | `instructors` | Instructors (`INS-` refs): name, qualifications, hourly rate, `active\|inactive` |
| 46 | `lesson_types` | Types by code: duration, price, rider cap, tax bp |
| 47 | `lessons` | Booked lessons (`LES-` refs) with price/tax/duration/hourly snapshots |
| 48 | `lesson_riders` | Riders per lesson: owner, rider name, optional horse |
| 49 | `lesson_packages` | Prepaid credits (`PKG-` refs) per owner and type, with expiry |

Money is integer USD cents and tax is integer basis points; no
floats touch either. Nothing is silently clamped, defaulted, or
skipped: invalid input raises a typed error (validation 2, not
found 3, conflict 4). Owners and horses already exist on this base,
so riders and packages carry real foreign keys. `lessons.package_id`
references `lesson_packages(id)` since integrity migration 89
(packages land in migration 49, after lessons in 47); the service
also validates it inside the booking transaction.

## Booking rules

- `ends_at` is `starts_at + duration_min`, computed and stored at
  booking. Price, tax bp, tax cents, duration, and the instructor's
  hourly rate are snapshots: later type or rate changes never
  rewrite a booked lesson.
- Booking runs in one `BEGIN IMMEDIATE` transaction that re-checks
  rider capacity (`riders <= max_riders`), instructor overlap, and
  horse overlap (lesson horse and every rider horse) before
  inserting, so concurrent bookings cannot oversell a lesson or
  double-book an instructor or horse. Overlap is half-open
  `[starts_at, ends_at)`: touching endpoints do not conflict, and
  cancelled/no-show lessons free their slot.
- Only active instructors take new lessons. Archived owners and
  retired/deceased horses cannot book. Duplicate riders (same owner
  and name) on one lesson are a conflict.
- `lesson add-rider` adds one rider to a booked lesson, checking
  capacity and horse overlap inside the same transaction.
- `lesson book --arena ARE-...` reserves an arena for the lesson
  (see [arena.md](arena.md)): the arena must be active, riders
  must fit its capacity, and the interval must not overlap live
  arena bookings, blocks, or other linked lessons. The lesson
  view carries `arena_ref`; `add-rider` re-checks arena capacity.

## Packages and credits

A package holds prepaid credits for one owner and one lesson type,
expiring on `expires_on`. Selling an already-expired package is
rejected. A credit is **reserved** at booking (`credits_used`
increments in the booking transaction) and then finalized:

- completion or no-show: credit is **consumed** (no-show keeps it);
- cancellation at least 24h before start (exactly 24h counts):
  credit is **refunded**;
- cancellation inside 24h: credit is **forfeited**, unless
  `--waive` is passed with a `--reason`, which refunds it and is
  recorded in the audit detail. `--waive` without a reason, or
  where no credit would be forfeited, is a validation error.

The package owner must be one of the riders, the package type must
match the lesson type, a credit must remain, and `expires_on` must
not be before the lesson date (expiry on the lesson date is still
usable). Every violation is a conflict and rolls the booking back.

## Lifecycle and pay

Lessons move `booked -> completed`, `booked -> cancelled`, or
`booked -> no_show`; terminal states are immutable except notes
(`lesson note`). Instructors move `active <-> inactive`; deactivating
does not touch already-booked lessons.

Instructor pay accrues per completed lesson as
`round_half_up(hourly_cents_snapshot * duration_min / 60)`, rounded
half-up **per lesson**, never on the period total.
`instructor pay REF --from YYYY-MM-DD --to YYYY-MM-DD` reports the
inclusive period with each lesson's minutes and pay in USD cents.
Booked, cancelled, and no-show lessons do not accrue pay.

## CLI

Global flags come before the subcommand. Every command supports
`--json`; text output mirrors the JSON fields exactly, with money in
USD cents in both. Mutations require a non-blank `--actor`. List
commands take `--limit/--offset/--sort` with an allow-list of sort
fields. Rider specs are `OWNER_REF:NAME[:HORSE_REF]`, repeatable.

```bash
hoofline --db yard.db instructor add --actor jo --name "Pat Lane" \
  --qualifications "BHS Stage 3" --hourly-cents 4500
hoofline --db yard.db lesson type set --actor jo --code PRIVATE \
  --name "Private lesson" --duration-min 60 --price-cents 6000 \
  --max-riders 2 --tax-bp 1000
hoofline --db yard.db lesson package sell --actor jo \
  --owner OWN-ABC123 --type PRIVATE --credits 4 \
  --expires-on 2027-06-30 --price-cents 20000
hoofline --db yard.db lesson book --actor jo --type PRIVATE \
  --instructor INS-ABC123 --starts-at 2027-01-10T10:00:00Z \
  --rider OWN-ABC123:"Sam Reed":HRS-ABC123 --package PKG-ABC123
hoofline --db yard.db lesson cancel LES-ABC123 --actor jo \
  --at 2027-01-09T09:00:00Z --waive --reason "yard flooded"
hoofline --db yard.db lesson complete LES-ABC123 --actor jo
hoofline --db yard.db instructor pay INS-ABC123 \
  --from 2027-01-01 --to 2027-01-31
hoofline --db yard.db --json lesson metrics
```

Health reporting includes a `lessons` check (overlapping live
lessons or over-capacity lessons are an error; active instructors,
lesson count, and remaining package credits are reported as detail)
and a `metrics.lessons` block in the JSON health report.
