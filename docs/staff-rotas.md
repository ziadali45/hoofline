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
