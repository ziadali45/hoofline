# Staff rotas

Staff rotas (migrations 55-59) cover staff members, shift
definitions, dated assignments, clock entries, and leave
requests. Money is integer USD cents everywhere. Every mutation
takes `--actor`, validates loudly (nothing is clamped, defaulted,
or skipped), and appends an audit entry in the same
`BEGIN IMMEDIATE` transaction as the change it describes.

## Model

- **Staff** (`STF-` refs): name, role (`groom`, `instructor`,
  `manager`, `yard_hand`), hourly rate in USD cents, and a weekly
  cap in hundredths of an hour (`3750` means 37.5 hours). Staff
  are `active` or `inactive`; only active staff take new
  assignments or leave. Editing a staff member never rewrites
  existing assignments, which snapshot the hourly rate.
- **Shifts** (by code, e.g. `EARLY`): yard-local `HH:MM` start
  and end, unpaid break minutes, and an explicit `overnight`
  flag. Paid minutes are the gross window minus the break;
  overnight shifts wrap past midnight (`22:00`-`06:00` with a
  60-minute break is 420 paid minutes). The flag must agree with
  the wall times, and paid minutes must be 1..960. Redefining a
  shift by code only affects future assignments.
- **Assignments** (`ROT-` refs): one staff member, one shift, one
  yard date, with the local start/end window, paid minutes,
  break, and hourly rate snapshotted. States are
  `planned -> worked | absent | swapped`; terminal states stay
  queryable and are never hard-deleted.
- **Time entries**: one per assignment, with UTC clock-in/out
  timestamps at whole-minute precision and an approval step.
- **Leave** (`LVE-` refs): inclusive date span, kind (`annual`,
  `sick`, `unpaid`), states `requested -> approved | declined`
  and `approved -> cancelled`.

## Assignment rules

Assigning re-checks every rule inside one transaction:

- Staff and shift must be active.
- No half-open overlap `[start, end)` with a live
  (`planned`/`worked`) assignment; touching endpoints do not
  overlap, but they do break the rest rule.
- At least 11 hours of rest between the end of one live
  assignment and the start of the next, in both directions,
  including across overnight shifts.
- No overlap with approved leave. An overnight shift starting
  the evening before leave starts still overlaps it.
- The Monday-Sunday week total of live assigned minutes must
  not exceed the cap. Comparison is exact in hundredths:
  `minutes * 100 <= max_hours_week_x100 * 60`, so 37.5 hours is
  exactly 2250 minutes. Exceeding the cap requires `--overtime`
  with `--overtime-reason`; the flag is rejected when the cap
  is not actually exceeded, and a reason without the flag is
  rejected too.

## Swaps and absences

`rota swap REF --staff STF-... --reason ...` marks the original
assignment `swapped` and creates a new planned assignment for the
replacement on the same shift and date, preserving the original
snapshot window even if the shift was redefined since. Every
assignment rule is re-checked for the replacement (including
their weekly cap, so `--overtime` may be needed), the replacement
is paid at their own rate, and both sides are audited
(`rota.swap_out`, `rota.swap_in`). The new assignment links back
via `swapped_from_id`.

`rota absent REF --reason ...` marks a planned assignment absent.
Absent assignments earn nothing and no longer count against the
weekly cap or rest rule, so the slot can be reassigned. An
assignment with a time entry cannot be marked absent.

## Clock entries and pay

`rota clock-in REF --at 2026-01-05T06:00:00Z` opens the entry for
a planned assignment; `rota clock-out` closes it and moves the
assignment to `worked`. Clock-out must be after clock-in, within
24 hours, and the elapsed time must exceed the unpaid break.

`rota approve REF` fixes the paid minutes: elapsed minus the
break snapshot, or fewer when the approver passes
`--approved-minutes` (never more). Pay per entry is
`round_half_up(approved_minutes * hourly_cents / 60)`, rounded
per entry in USD cents, using the assignment's rate snapshot.

`staff pay STF-... --from YYYY-MM-DD --to YYYY-MM-DD` totals
approved entries whose assignment date falls in the inclusive
period (an overnight shift belongs to its start date), and
reports absent assignments in the same period. Unapproved
entries, absent assignments, and swapped originals earn nothing.

## Leave

A request may not overlap the same staff member's requested or
approved leave (declined/cancelled leave frees the window).
Approving leave that contains a live assignment is a conflict:
swap or mark those assignments absent first. Cancelling approved
leave may record a reason; a reason on approve/decline is
rejected. Leave spans are at most 366 days.

## CLI

Global flags precede the subcommand
(`hoofline --db yard.db --json rota list`). Text output mirrors
JSON fields exactly. List commands take `--limit/--offset/--sort`
with allow-listed sort fields.

```text
staff add|show|list|update|activate|deactivate|pay
shift define|show|list|activate|deactivate
rota assign|show|list|week|swap|absent|metrics
rota clock-in|clock-out|approve|entry|entries
leave request|show|list|approve|decline|cancel
```

`rota week --staff STF-... --date YYYY-MM-DD` shows the
Monday-Sunday week containing the date, with assigned minutes,
the cap in hundredths of a minute (`cap_minutes_x100`), the
remaining allowance in the same unit, and the overtime count, so
fractional-hour caps never need rounding to display.

## Health and metrics

The `rotas` health check errors when live assignments overlap or
sit inside approved leave (both should be impossible through the
CLI; the check catches direct database edits). Health reports
carry a `metrics.rotas` group: staff/shift counts, assignments
and entries and leave by status, overtime assignments, approved
minutes, and the two invariant counters. `hoofline metrics`
exports them flattened, e.g. `rotas_staff_active` and
`rotas_approved_minutes`.
