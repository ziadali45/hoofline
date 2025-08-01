# Notifications and reminders

Group 14 of the Hoofline build: migrations 75-79, the notification
service modules (`hoofline.notify_rules`, `hoofline.notify_schedules`,
`hoofline.notify_queue`, `hoofline.notify_sources`,
`hoofline.notify_sweep`, `hoofline.notify_delivery`,
`hoofline.notify_digest`, `hoofline.notify_report`, re-exported by the
`hoofline.notifications` facade), and the `notify` / `digest` CLI
commands.

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 75 | `notification_rules` | Event + channel + `lead_days`, enabled flag, unique code |
| 76 | `notifications` | Queued messages (`NTF-` refs), unique `dedupe_key`, status, attempts |
| 77 | `notification_deliveries` | Every delivery attempt: sent, failed, suppressed, no_transport |
| 78 | `reminder_schedules` | Named cron-like sweeps with `last_run_at` |
| 79 | `digests` | Period summaries with snapshotted status counts and body |

Money mentioned in a message body is integer USD cents. Nothing is
silently clamped, defaulted, or skipped: invalid input raises a typed
error (validation 2, not found 3, conflict 4), and every mutation
takes `--actor` and audits in the same `BEGIN IMMEDIATE` transaction.

## Rules and events

A rule binds one event to one channel (`log`, `email`, `sms`,
`webhook`) with a lead time of 0-365 days. Events: `invoice_due`,
`invoice_overdue`, `vaccination_due`, `worming_due`, `visit_tomorrow`,
`lesson_tomorrow`, `passport_expiry`, `stock_reorder`, `tack_fit_due`,
`loan_overdue`, and `contract_notice_end`. Editing a rule never
rewrites notifications already queued: event and channel are
snapshotted onto each message. Disabling a rule stops new generation
and suppresses its still-queued messages at send time.

## Sweep

`notify sweep` evaluates every enabled rule in one transaction and
queues candidates under the dedupe key `rule|entity|due_date`, so
re-running a sweep creates zero duplicates (collisions are counted as
skipped). Windows are inclusive: due/expiry events use
`due <= today + lead_days` (already-overdue rows included, dedupe
stops repeats), tomorrow-style events use `[today, today + lead_days]`,
overdue events are strictly past, and stock reorder is due today so
it reminds daily until restocked. Recipients resolve to the owner
(email or phone by channel, else the owner ref) or to `yard` for
yard-level events. Tack events read the group 13 tack tables
(migrations 70-74): fit checks by `next_due_on`, loans by `due_on`
with the borrower as recipient.
A sweep may name a reminder schedule, which stamps its `last_run_at`;
a disabled schedule refuses loudly. Schedules are validated 5-field
cron-like expressions; an external timer invokes the sweep.

## Delivery

State machine: `queued -> sent | failed | suppressed`,
`failed -> queued` (retry) or `dead`, `dead -> queued` (manual retry,
attempts reset). `notify send-pending` first requeues failures whose
retry time has arrived, then attempts due queued messages in due-date
order, bounded by `--limit` (1-500, never clamped).

The `log` channel is delivered by writing the delivery row itself.
Email, sms, and webhook have no configured transport in this build:
those messages stay `queued` with an explicit `no_transport` delivery
record and reason -- never fake-sent. A transport callable can be
injected at the service layer (tests, a future SMTP/webhook adapter);
its failures retry after +1h, +6h, and +24h, and a fourth failure
goes `dead`. Every attempt is a delivery row with actor, result, and
detail. Manual `notify suppress --reason` and `notify retry` cover
operator intervention; both are audited.

## Digests

`digest generate --period` accepts a day (`2027-01-05`), a month
(`2027-01`), or an ISO week (`2027-W01`). It snapshots counts by
status for notifications created in the period -- the stored total
always equals the sum of its status counts -- plus a plain-text body
breaking the same rows down by event and channel. Regenerating a
period conflicts unless `--replace` is explicit.

## CLI and health

```text
notify rule set|list|show|enable|disable
notify schedule set|list|show|enable|disable
notify queue|sweep|list|show|send-pending|suppress|retry|deliveries|metrics
digest generate|show|list
```

List commands take `--limit/--offset/--sort` through the shared page
and sort allow-lists; `--json` mirrors text fields exactly. The
top-level health report gains a `notifications` check (broken
invariants are an error, dead messages a warning) and
`metrics.notifications` counters, flattened into `hoofline metrics`
with the `notifications_` prefix.
