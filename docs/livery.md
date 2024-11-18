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
