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
