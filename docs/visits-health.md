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

`horse_id` and `bill_owner_id` are plain positive integers: the
shipped health migrations (40-44) declare no foreign keys to
`horses` or `owners`, and no later migration adds them, so services
validate the id shape only. A billed visit records
`billing_status = pending_invoice` with the exact `billed_cents`
and owner; health never invents an invoice row, and the pending
total surfaces in `health metrics`.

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

## Health events and programmes

Health events are append-only (a correction is a new event) with
severity 1-5 and an optional link to the visit that found them; a
linked visit must belong to the same horse.

Vaccination and worming share one programme engine. A programme
is one (horse, vaccine/product) pair with an interval in days.
Setting a programme creates or explicitly updates it and reports
`created`; `next_due_on` comes from `last_on + interval_days` or an
explicit date, and the two must agree when both are given.
Recording a dose requires an active programme, rejects a
`given_on` before the last dose, and advances `next_due_on` by the
interval **from `given_on`**, so a late dose carries no drift debt.
Vaccination doses record batch and given-by; worming doses record
`dose_mg` (> 0) and `weight_kg_x10`, with dose-per-kg reported in
x100 round-half-up integer arithmetic.

Due lists are `next_due_on <= today + window` with the boundary
inclusive; overdue is `next_due_on < today`. The window defaults
to 14 days at the CLI edge (`--window-days`) and `--today`
defaults to the current UTC date there; both are echoed in the
payload, and the service layer always takes them explicitly.
`health due` merges vaccination, worming, and completed-visit
next-due dates into one sorted list.

## CLI

Global flags come before the subcommand. Every command supports
`--json`; text output mirrors the JSON fields exactly, with money
in USD cents in both. Mutations require a non-blank `--actor`.
List commands take `--limit/--offset/--sort` with an allow-list of
sort fields. Bare `hoofline health` still prints the system health
report; health records live under `health event|due|metrics`.

```bash
hoofline --db yard.db pro add --actor sam --kind farrier --name Pat
hoofline --db yard.db visit schedule --actor sam --horse-id 7 \
  --professional PRO-ABC123 --scheduled-at 2026-03-01T09:00:00Z \
  --duration-min 60 --kind routine
hoofline --db yard.db visit confirm VIS-ABC123 --actor sam
hoofline --db yard.db visit complete VIS-ABC123 --actor sam \
  --findings "shod all round" --cost-cents 9000 --interval-days 42 \
  --bill --bill-owner-id 3
hoofline --db yard.db vacc programme set --actor sam --horse-id 7 \
  --vaccine flu --interval-days 365 --last-on 2025-03-01
hoofline --db yard.db worm record --actor sam --horse-id 7 \
  --product ivermectin --given-on 2026-03-26 --dose-mg 6000 \
  --weight-kg-x10 5000
hoofline --db yard.db --json health due --window-days 14
hoofline --db yard.db health metrics
```

The top-level health report includes a `health_records` check
(overdue programmes warn, with counts as detail) and a
`metrics.health_records` block in its JSON form.
