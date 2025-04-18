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
