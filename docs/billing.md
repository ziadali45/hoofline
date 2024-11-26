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
