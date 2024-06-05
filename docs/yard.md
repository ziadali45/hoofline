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
