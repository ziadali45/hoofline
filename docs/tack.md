# Tack and equipment (migrations 70-74)

Items carry a `TAC-` reference and a kind (`saddle`, `bridle`,
`rug`, `boots`, `other`). An item is yard-owned when its owner is
null; owner tack can be assigned only to that owner's horses.
Money is integer USD cents, dates are yard-local `YYYY-MM-DD`,
and timestamps are UTC ISO with `Z`. Every mutation runs in one
`BEGIN IMMEDIATE` transaction with its audit entry in the same
commit, and nothing is hard-deleted.

## Lifecycle

Condition (`new`, `good`, `worn`, `repair`) and status (`stored`,
`in_use`, `repair`, `retired`, `lost`) move together for repair:
an item in repair can neither be assigned nor loaned. `retired`
and `lost` are terminal; loss requires a note. `in_use` is entered
only by assignment and left by unassigning, a failed safety
check, repair, retirement, or loss.

## Assignments and loans

One active assignment and one active loan per item, enforced by
partial unique indexes as well as in the service. Assigning moves
`stored -> in_use`; unassigning closes the dated row. Only
`stored` items can be loaned, to a named borrower with a due
date; returning stamps `returned_at` and never edits the loan
terms. Unreturned loans past `due_on` are overdue and feed the
`loan_overdue` notification event.

## Maintenance, fit checks, and value

Maintenance kinds are `clean`, `repair`, and `fit_check`. A fit
check is saddle-only and schedules the next one 180 days out,
stored as `next_due_on` and never recomputed on read; it feeds
the `tack_fit_due` notification event. Safety checks record a
`pass`/`fail` result, and a failure takes the item out of use.
Value is straight-line depreciation over 60 months from the
purchase price; retired and lost items are listed with their
value but excluded from the yard total. The overdue report lists
saddles past fit due and loans past due for an explicit `today`;
due today is not overdue.
