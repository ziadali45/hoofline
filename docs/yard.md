# Stables, paddocks, and turnout

Group 3 of the domain build: migrations **20–24**. Money does not
appear in this domain; where prices arrive later they are integer
USD cents as everywhere in Hoofline.

| Migration | Tables |
| --- | --- |
| 20 | `boxes` |
| 21 | `paddocks` |
| 22 | `box_assignments` |
| 23 | `turnout_groups`, `turnout_group_members` |
| 24 | `turnout_sessions`, `turnout_session_horses` |

## The `horse_id` convention (parallel domains)

Owners (migrations 10–14) and horses (15–19) are built in parallel
branches, so their tables are not on `main` yet. Every `horse_id`
here is therefore a **plain positive integer with no foreign key**.
Services reject `horse_id < 1`, booleans, and non-integers, and
never clamp. Facts the horses domain will own are asserted by the
caller until it lands — notably the isolation flag
(`--horse-isolation` on `box assign`, stored on the assignment).
Once both blocks are on `main`, a follow-up migration can add real
foreign keys and replace the asserted flag with a lookup; the
stored `horse_isolation` column keeps history readable either way.
`owner_id` does not appear in this group at all.

## Boxes and assignments

A box has a `BOX-` reference, barn, name (unique per barn), floor
area as `size_m2_x10` (144 = 14.4 m², range 50–1000), and kind
`standard | foaling | isolation`. Stored status is
`available | maintenance | retired`; **occupied is derived** from
an assignment covering the date you ask about (`--on-date`,
default today UTC), so future bookings never corrupt stored state.

State machine: `available -> maintenance -> available`,
`available -> retired` (terminal). Maintenance and retirement are
blocked while an assignment covers today or the future — unassign
first. A maintenance or retired box cannot be assigned.

Assignments are half-open `[from_date, to_date)`; `to_date` null is
open-ended, and touching ranges do not conflict. One horse per box
and one box per horse are both checked, for the full range,
inside one `BEGIN IMMEDIATE` transaction with bound parameters.
Isolation boxes accept only horses asserted to carry the isolation
flag. `box unassign` ends an active assignment at a date
(exclusive); ending later than planned is allowed only if the
extended range still overlaps nothing.

## Paddocks and turnout groups

A paddock has a `PAD-` reference, unique name, `area_m2`
(100–1,000,000), `capacity_horses` (1–100), and surface
`grass | sand | woodchip | all_weather`. State machine:
`open -> resting -> open`, `open|resting -> retired` (terminal).
A resting paddock takes no new groups and no turnout sessions;
existing groups stay recorded. Retirement is blocked while an
active group points at the paddock.

A turnout group is a named set of horses bound to one paddock,
created only while the paddock is open. Group size never exceeds
`capacity_horses`: the member count, duplicate check, and insert
share one `BEGIN IMMEDIATE` transaction, so capacity cannot be
raced. A horse may belong to several groups (different days);
simultaneous turnout is prevented at session level. Groups move
`active -> archived` (terminal, membership kept for history) and
cannot archive while a session is still out.

## Turnout sessions

`turnout out` opens a session for a group on one yard date and
snapshots its members, so later membership edits never rewrite
history. `out_at`/`in_at` are UTC ISO timestamps whose date part
must equal the yard date; `in_at` must be after `out_at` on the
same yard date (overnight turnout is two sessions). The group must
be active and non-empty, the paddock open and within capacity,
and no member horse may already be in an overlapping session:
intervals are half-open `[out_at, in_at)` and an open session
overlaps everything after its `out_at`, so sessions are recorded
live, out then in. Bringing a group in at the exact moment another
session starts is allowed (touching endpoints).

## CLI

Global `--db`/`--json` come before the command. Every mutation
requires `--actor` (blank is a validation error, exit 2); conflicts
exit 4, missing records exit 3. Every list takes
`--limit/--offset/--sort` with a per-table sort allow-list, and
`--json` mirrors the text fields exactly. Yard commands apply
pending migrations idempotently before running.

```bash
hoofline --db yard.db box add --actor sam --barn North --name B1 \
  --size-m2-x10 144 --kind standard
hoofline --db yard.db box assign --actor sam --box-id 1 --horse-id 7 \
  --from-date 2027-01-01 --to-date 2027-02-01
hoofline --db yard.db box list --on-date 2027-01-15
hoofline --db yard.db box unassign --actor sam --assignment-id 1 \
  --to-date 2027-01-20
hoofline --db yard.db box maintenance --actor sam --id 1
hoofline --db yard.db paddock add --actor sam --name "Top Field" \
  --area-m2 8000 --capacity-horses 4 --surface grass
hoofline --db yard.db paddock rest --actor sam --id 1
hoofline --db yard.db turnout group create --actor sam \
  --name Morning --paddock-id 1
hoofline --db yard.db turnout group add-horse --actor sam \
  --group-id 1 --horse-id 7
hoofline --db yard.db turnout out --actor sam --group-id 1 \
  --date 2027-01-05 --out-at 2027-01-05T08:00:00Z
hoofline --db yard.db turnout in --actor sam --session-id 1 \
  --in-at 2027-01-05T12:00:00Z
hoofline --db yard.db yard occupancy --on-date 2027-01-15
hoofline --db yard.db yard metrics
hoofline --db yard.db yard health
```

## Occupancy, metrics, health

`yard occupancy` is a snapshot on one date: occupied boxes over
boxes in `available` status (maintenance/retired are not sellable
capacity), reported as numerator, denominator, and integer basis
points rounded half-up — never a bare percent, and `occupancy_bp`
is null when the denominator is zero. It also counts paddocks by
status, open paddock capacity, active groups, sessions out, and
horses out. `yard metrics` emits plain counters
(`yard_boxes_total`, `yard_turnout_sessions_out`, …) in the
observability snapshot shape. The top-level `health` report gains
a `yard` check plus `yard`/`metrics` payload sections: invariant
violations (overlapping assignments, over-capacity groups,
overlapping sessions) are errors, sessions still out from before
today are a warning. Every mutation appends a hash-chained audit
entry in the same transaction as the change.
