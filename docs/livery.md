# Livery contracts

Group 4 of the Hoofline build: migrations 25-29, the contract
service modules (`hoofline.contracts`, `contract_lifecycle`,
`contract_extras`, `contract_changes`, `contract_charge`,
`contract_deposits`, `contract_documents`, `livery_report`,
re-exported by the `hoofline.livery` facade), and the `contract`
CLI commands.

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 25 | `contracts` | One horse + one (co-)owner, package, monthly price |
| 26 | `contract_services` | Included extras: coded monthly lines |
| 27 | `contract_changes` | Dated package/price/notice/end changes |
| 28 | `deposits`, `deposit_deductions` | Held money, itemized deductions |
| 29 | `contract_documents` | Document register (metadata + SHA-256) |

Owners (10-14) and horses (15-19) are already on main, so
`contracts.horse_id` and `contracts.owner_id` are real foreign
keys. Money is integer USD cents; dates are yard-local
`YYYY-MM-DD`. Nothing is silently clamped, defaulted, or skipped:
invalid input raises a typed error (validation 2, not found 3,
conflict 4).

## Rules

- The contract owner must be a (co-)owner of the horse in
  `horse_owners`, the owner must be `active`, and a `retired` or
  `deceased` horse takes no contract. Checked at creation and
  again at activation.
- Packages: `full`, `part`, `grass`, `retirement`, `rehab`.
  `monthly_cents > 0`; `ends_on > starts_on` when set;
  `notice_days` is explicit, 0-365.
- State machine: `draft -> active -> suspended -> active`,
  `active|suspended -> notice -> ended`, `draft -> cancelled`.
  Ended/cancelled are terminal. Any other pair is a conflict
  naming the from/to states.
- At most one live contract per horse (`active`, `suspended`, or
  `notice`), enforced in the transaction and by a partial unique
  index. Drafts may multiply.
- Billing may only charge `active` and `notice` contracts
  (`billable` in every view); a suspended contract never bills.
- Suspending or cancelling requires a reason, stored in audit.

## Changes, notice, and proration

- Package, price, notice period, and fixed end never edit
  history: `contract change` writes a dated row. Effective today
  or earlier it applies immediately; a future change stays
  `pending` until `contract changes apply-due` runs (idempotent).
  A newer change to the same field supersedes a pending one.
- Notice: `termination_on >= today + notice_days`, unless
  `--waive-notice` with a reason (stored and audited). Ending is
  only on or after the termination date.
- `contract charge --from D --to D` prorates the base price for
  the half-open period, splitting at calendar-month and
  rate-change boundaries. Each segment is
  `round_half_up(monthly_cents * days / days_in_month)` in integer
  arithmetic, so a mid-month change prices both sides exactly.

## Extras, deposits, documents

- Extras are coded monthly lines (`qty * unit_cents`), one active
  row per code. Removal stamps `effective_to` and keeps history.
- Deposits: returns may never exceed
  `held - deductions - already returned`. Deductions are itemized
  rows (they become billing lines in group 5). Over-return and
  over-deduction are conflicts, never clamps.
- Documents are metadata only (kind, title, location, optional
  SHA-256, signing date). Voiding keeps the row with a reason.

## CLI

```bash
hoofline --db yard.db contract create --actor jo --horse HRS-ABC123 \
  --owner OWN-ABC123 --package full --monthly-cents 65000 \
  --starts-on 2026-01-01 --notice-days 30
hoofline --db yard.db contract activate CON-ABC123 --actor jo
hoofline --db yard.db --json contract list --status active
hoofline --db yard.db contract charge CON-ABC123 \
  --from 2026-01-01 --to 2026-02-01
hoofline --db yard.db contract metrics
```

Every list takes `--limit/--offset/--sort` (allow-listed);
`--json` mirrors the text fields exactly. The `livery` health
check re-verifies invariants (one live contract per horse,
co-owner rule, deposit balances) and `metrics.livery` in the
health report carries monthly totals in USD cents.
