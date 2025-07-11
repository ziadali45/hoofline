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
yard-level events. Tack events yield nothing until the group 13 tack
tables exist, then read them by the design's table and column names.
A sweep may name a reminder schedule, which stamps its `last_run_at`;
a disabled schedule refuses loudly. Schedules are validated 5-field
cron-like expressions; an external timer invokes the sweep.
