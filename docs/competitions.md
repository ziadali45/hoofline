# Competitions and entries

Group 12 of the Hoofline build: migrations 65-69, the competition
service modules (`hoofline.competitions`,
`hoofline.competition_classes`, `hoofline.competition_entries`,
`hoofline.competition_results`, `hoofline.competition_fees`,
`hoofline.competition_report`, re-exported by the
`hoofline.competition` facade), and the `competition` / `class` /
`entry` / `result` CLI commands.

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 65 | `competitions` | Shows (`CMP-` refs): venue, start/end/close dates, status |
| 66 | `competition_classes` | Classes by code: entry fee cents, hard capacity |
| 67 | `competition_entries` | Entries (`ENT-` refs) with fee snapshot and refund |
| 68 | `competition_results` | One result per entry: placing, score x100, prize |
| 69 | `entry_fees` | Fee row per entry, optionally linked to an invoice |

Money is integer USD cents, scores are integer hundredths
(`score_x100`), and refunds are integer basis points rounded
half-up. Horses, owners, passports, vaccination programmes, and
invoices already exist on this base, so every cross-block
reference is a real foreign key from the start. Dates are
yard-local `YYYY-MM-DD` with `entries_close_on <= starts_on <=
ends_on`; nothing is silently clamped, defaulted, or skipped —
invalid input raises a typed error (validation 2, not found 3,
conflict 4). Every mutation names `--actor`, runs in one
`BEGIN IMMEDIATE` transaction, and appends its audit entry in
the same commit.

## Lifecycle

Competition: `draft -> open -> closed -> running -> finished`,
plus `draft|open -> cancelled`. Opening requires at least one
class. Running requires the yard date inside
`[starts_on, ends_on]`. Finishing requires every entry in a
terminal outcome. Draft fields may be replaced with
`competition update`; once open, dates and venue are frozen
because entries were accepted against them. Cancelling a
draft/open competition withdraws live entries with a 100% fee
refund in the same transaction; records are never hard-deleted.

Entry: `entered -> withdrawn`, or `entered -> started ->
placed|eliminated|retired`. Starting and recording a result
require the competition to be `running`. Any transition not in
the explicit tables is a conflict naming the from/to states.

## Entry rules

Entry is accepted only while the competition is `open` and
`today <= entries_close_on` (the close date itself is allowed).
The horse must not be retired/deceased and the owner must not
be archived. Two eligibility gates are checked in the entry
transaction:

- Passport: the horse must have one, expiring no earlier than
  `ends_on` (expiring exactly on `ends_on` is allowed).
- Vaccination: at least one active vaccination programme, and
  none due before `starts_on` — a programme due exactly on the
  start date is still current that day.

Class capacity is a hard cap on live (non-withdrawn) entries,
and a horse may hold only one live entry per class; both are
re-checked inside the `BEGIN IMMEDIATE` transaction so
concurrent entries cannot oversell a class. The class fee is
snapshotted onto the entry and its `entry_fees` row at entry
time: repricing a class (`class set-fee`, draft/open only)
never rewrites entered fees, and capacity may not be resized
below the live entry count.

Withdrawal refund tiers, by yard date: 100% (10000 bp) through
and including `entries_close_on`, 50% (5000 bp) after close but
before `starts_on`, and 0% from `starts_on` onward. The refund
is the half-up bp share of the fee snapshot; the fee row moves
to `refunded`/`partially_refunded` unless already invoiced, in
which case the refund fields update and the status stays
`invoiced`. A withdrawal frees the class place immediately.

## Results and fees

A result is recorded once per started entry. `placed` requires
a placing; `eliminated`/`retired` must not carry one. Placings
1-6 are unique per class unless every entry sharing the placing
is marked tied (`--tied` on both); a partial unique index
backstops the service check. Placings below 6 may repeat
freely. Prize money is recorded in cents, never netted against
fees automatically.

`competition fees` reports gross/refund/net cents and invoiced
counts per class plus prize totals. `entry link-invoice` bills
a fee on an existing invoice: it must belong to the same owner
and not be void, a fee already billed elsewhere is a conflict,
and a fully refunded fee cannot be billed. Linking never
invents an invoice row.

## CLI

```bash
hoofline --db yard.db competition create --actor jo --name "Spring Show" \
  --venue "Main Arena" --starts-on 2027-05-10 --ends-on 2027-05-11 \
  --entries-close-on 2027-05-01
hoofline --db yard.db class add CMP-XXXXXX --actor jo --code DRESSAGE \
  --name Novice --entry-fee-cents 2500 --max-entries 20
hoofline --db yard.db competition open CMP-XXXXXX --actor jo
hoofline --db yard.db entry add CMP-XXXXXX --actor jo --class DRESSAGE \
  --horse HRS-XXXXXX --rider-name "Sam Reed" --owner OWN-XXXXXX \
  --today 2027-04-15
hoofline --db yard.db entry withdraw ENT-XXXXXX --actor jo --today 2027-05-02
hoofline --db yard.db competition fees CMP-XXXXXX
hoofline --db yard.db result record ENT-XXXXXX --actor jo \
  --outcome placed --placing 1 --score-x100 6850 --prize-cents 10000
```

List commands take `--limit/--offset/--sort` with allow-listed
sort fields; `--json` mirrors text fields exactly. `--today`
defaults to the current UTC date where a command needs a yard
date. The top-level `health` report gains a `competitions`
check (capacity, duplicate placing, and fee-snapshot invariant
breaks are errors), `competition metrics` prints the counters,
and `hoofline metrics` exports them as `competitions_*`
Prometheus gauges.
