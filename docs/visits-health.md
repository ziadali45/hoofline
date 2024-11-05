# Visits and health records

Group 7 of the Hoofline build: migrations 40-44, the service
modules (`hoofline.professionals`, `hoofline.visits`,
`hoofline.visit_completion`, `hoofline.health_events`,
`hoofline.programmes`, `hoofline.programme_queries`,
`hoofline.vaccinations`, `hoofline.health_metrics`, re-exported by
the `hoofline.health_records` facade), and the `pro`, `visit`,
`vacc`, `worm`, and `health event|due|metrics` CLI commands.

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 40 | `professionals` | Farrier/vet/dentist/physio (`PRO-` refs), active/archived |
| 41 | `visits` | Horse visits (`VIS-` refs) with lifecycle, cost, billing |
| 42 | `health_events` | Illness/injury/treatment/observation, severity 1-5 |
| 43 | `vaccination_programmes`, `vaccination_records` | Vaccine intervals and doses |
| 44 | `worming_programmes`, `worming_records` | Product intervals and doses |

Money is integer USD cents. Dates are yard-local `YYYY-MM-DD`;
timestamps are UTC ISO with `Z`. Nothing is silently clamped,
defaulted, or skipped: invalid input raises a typed error
(validation 2, not found 3, conflict 4), and every mutation names
its actor and appends an audit entry in the same `BEGIN IMMEDIATE`
transaction.

`horse_id` and `bill_owner_id` are plain positive integers with no
foreign key yet: the horses/owners blocks were built in parallel.
Billing (group 5) has not merged either, so a billed visit records
`billing_status = pending_invoice` with the exact `billed_cents`
and owner instead of inventing an invoice row; group 5 turns those
into invoice lines when it lands.

## Professionals and visits

A professional's email is normalized to lower case and unique;
phone must be E.164-ish (`+` then 7-15 digits); the same kind, name,
and practice twice is a conflict. Archiving is blocked while the
professional has scheduled or confirmed visits, and archived
professionals take no new visits.

Visit lifecycle is an explicit table: `scheduled -> confirmed ->
completed`, `scheduled|confirmed -> cancelled` (reason required),
`scheduled -> no_show`. Terminal states never move; completing a
cancelled visit is a conflict naming both states. Duration is an
explicit `--duration-min`; overlap uses half-open intervals
`[scheduled_at, ends_at)` for both the horse and the professional,
so a visit starting exactly when another ends is allowed.
Rescheduling cancels the old visit and creates a replacement linked
by `rescheduled_from_id`, atomically: if the new slot conflicts,
the old visit stays scheduled.

Completion requires findings and explicit `--cost-cents` (>= 0).
`--interval-days` computes `next_due_on` from the completion date;
an explicit `--next-due-on` must agree with it when both are given.
Billing happens only on completion with `--bill` plus an explicit
`--bill-owner-id`; either flag without the other is a validation
error, never ignored.
