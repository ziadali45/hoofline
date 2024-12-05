# Pricing and billing

Group 5 of the Hoofline build: migrations 30-34, the billing
service modules (`hoofline.pricing`, `hoofline.invoices`,
`hoofline.invoice_queries`, `hoofline.invoice_lifecycle`,
`hoofline.billing_generate`, `hoofline.payments`,
`hoofline.credits`, `hoofline.billing_report`, shared arithmetic
in `hoofline.billing_common`, re-exported by the
`hoofline.billing` facade), and the `price` / `invoice` /
`payment` / `credit` / `billing` CLI commands.

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 30 | `price_list` | Versioned prices: code, unit cents, tax bp, effective date |
| 31 | `invoices` | Invoices (`INV-` refs): owner, period, status, stored totals |
| 32 | `invoice_lines` | Lines with qty x100, unit cents, discount/tax bp, amounts |
| 33 | `payments` | Payments (`PAY-` refs): method, received date, status |
| 34 | `credit_notes` + `credit_allocations` | Credits (`CRN-` refs) and their applications |

Money is integer USD cents, percentages are integer basis points
(bp), and quantities are hundredths (`qty_x100`: 250 means 2.50).
No floats touch money, and nothing is silently clamped, defaulted,
or skipped: invalid input raises a typed error (validation 2,
not found 3, conflict 4), and every mutation requires a non-blank
actor and appends an audit entry in the same transaction.

`contract_id` on invoices and lines is a plain positive integer
with no foreign key yet: livery contracts (migrations 25-29) are
built in parallel and no contracts table exists in this tree.
Services validate the id shape only and never invent a contract
row; a later migration can add the foreign key. `owner_id` does
reference `owners(id)`, and archived owners cannot be billed.

## Arithmetic (exact, shown on every line)

All rounding is half-up in integers, sign-symmetric for credits:

- Line gross: `round_half_up(qty_x100 * unit_cents / 100)`.
- Discount: `round_half_up(gross * discount_bp / 10000)`; the stored
  line amount is gross minus discount.
- Tax per line: `round_half_up(amount * tax_bp / 10000)`. The bp
  values used are stored on the line, so reprints never drift.
- Invoice totals are sums of line amounts and line taxes, never
  recomputed from a grand total.
- Balance: `total_cents - paid_cents - credited_cents`.
- Monthly livery proration splits the half-open period at calendar
  month boundaries; each segment is
  `round_half_up(monthly_cents * days_used / days_in_month)` and
  becomes its own line naming the days (leap February is 29).
- Late fee: `min(cap, round_half_up(balance * bp * periods / 10000))`
  where periods counts started 30-day periods past the due date;
  the cap applies only when explicitly configured.

Example: qty 2.50 at 3333 cents is 8332.5, stored as 8333; tax at
500 bp on 1050 cents is 52.5, stored as 53.

## Prices

A price is identified by (code, effective_from). Setting a price
never edits history: a change is a new version with a later
effective date, and setting the same code on the same date again
is a conflict. The price in force on a date is the newest active
version effective on or before it. Deactivating a version retires
it (it stays listed) and lookup falls back to earlier versions.
Lines added from the price list copy unit cents and tax bp onto
the line, so later price changes never move an invoice.

## Invoices

State machine: `draft -> issued -> part_paid -> paid`, with
`issued|part_paid -> overdue` stored by the sweep, `draft -> void`,
and `issued|overdue -> void` only under the guard below. Any other
pair is a conflict naming the from/to states. Lines can only be
added to drafts. Issuing stamps `issued_on` and
`due_on = issued_on + terms_days`; terms come from the invoice, an
explicit argument, or the `billing_terms_days` setting — there is
no built-in default, and issuing without any of them fails loudly.

Monthly generation is idempotent per (owner, contract, period)
through a unique generation key: a re-run returns the existing
invoice flagged `already_generated` instead of billing twice. The
month is priced by an explicit `monthly_cents` or by a price code
resolved on the period start, never both and never neither.

Voiding a draft is plain. Voiding an issued invoice requires zero
live (recorded/cleared) payments and creates a credit note for
the outstanding balance, applied back to the invoice in the same
transaction, so the balance closes with an audit trail. A void
invoice stays queryable with its reason.

## Payments and credits

Payments move `recorded -> cleared -> bounced`. Recording
allocates against the invoice balance inside one
`BEGIN IMMEDIATE` transaction that re-reads the invoice, so two
payments cannot spend the same balance. Overpayment is a conflict
unless `--to-credit` is set: then the balance portion is the
payment and the excess becomes a credit note for the owner.
Bouncing a cleared payment reopens the balance it settled and the
invoice status is re-derived (paid back to part_paid/issued, or
overdue when past due).

Credit notes are issued against a source invoice or standalone,
then applied to open invoices of the same owner through allocation
rows. Applying never exceeds the credit remainder or the invoice
balance. Status stays `issued` while a remainder is unapplied and
becomes `applied` exactly when the remainder reaches zero.

## Statements, overdue, late fees, settings

`billing statement --owner-id` lists every invoice (draft and void
shown but excluded from money owed) and totals that sum exactly:
balance is invoiced minus paid minus credited over open invoices,
and net balance also subtracts unapplied credit.

`billing overdue-sweep --as-of` stores `overdue` on open invoices
past due with a balance; it is idempotent and the as-of date is
explicit. `billing late-fees --as-of` drafts one late-fee invoice
per overdue balance (never editing the original, never charging a
late-fee invoice itself), idempotent per invoice per day. The bp
and cap come from arguments or the `billing_late_fee_bp` /
`billing_late_fee_cap_cents` settings; bp has no silent default.

Settings are allow-listed (`billing_terms_days`,
`billing_late_fee_bp`, `billing_late_fee_cap_cents`), set with
`billing setting set KEY --value N --actor ...`, and shown with
explicit `null` when unset. Billing feeds the `billing` health
check (overdue money warns) and `metrics.billing` in the health
report: outstanding/overdue cents, counts by status, credit
remaining, and active price codes.

## CLI

Global flags come before the subcommand. Every command supports
`--json`; text output mirrors the JSON fields exactly, with money
in USD cents and quantities in x100 in both. Mutations require a
non-blank `--actor`. List commands take `--limit/--offset/--sort`
with an allow-list of sort fields.

```bash
hoofline --db yard.db billing setting set billing_terms_days \
  --actor sam --value 14
hoofline --db yard.db price set --actor sam --code FULL-LIVERY \
  --description "Full livery" --unit-cents 45000 --tax-bp 1000 \
  --effective-from 2027-01-01
hoofline --db yard.db invoice generate --actor sam --owner-id 1 \
  --contract-id 7 --period-start 2027-02-01 --period-end 2027-03-01 \
  --price-code FULL-LIVERY
hoofline --db yard.db invoice create --actor sam --owner-id 1 \
  --period-start 2027-02-01 --period-end 2027-03-01 \
  --line LIVERY:100:45000:1000:0:February
hoofline --db yard.db invoice issue INV-XXXXXX --actor sam \
  --issued-on 2027-02-01
hoofline --db yard.db payment record INV-XXXXXX --actor sam \
  --amount-cents 49500 --method transfer --received-on 2027-02-10
hoofline --db yard.db billing statement --owner-id 1
hoofline --db yard.db billing overdue-sweep --actor sam \
  --as-of 2027-02-16
hoofline --db yard.db billing late-fees --actor sam \
  --as-of 2027-03-20 --bp 500
```

Manual invoice lines use
`CODE:QTY_X100:UNIT_CENTS:TAX_BP:DISCOUNT_BP:DESCRIPTION`.
`payment record --to-credit` sends overpayment excess to a credit
note; `credit apply CRN-XXXXXX INV-XXXXXX --amount-cents N
--applied-on DATE` allocates credit. Exit codes: validation 2,
not found 3, conflict 4.
