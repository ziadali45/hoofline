# Hoofline

Hoofline is a command-line operations system for equestrian yards and
livery stables. It keeps owners, horses, stables, paddocks, livery
contracts, feed stock, professional visits, lessons, staff rotas,
transport, competitions, and tack in one local SQLite database.

The yard office runs it on a single machine or a small server. There is
no hosted service and no network dependency at runtime: the database
file is the system of record, and every mutation is attributed to a
named actor and written to an append-only audit chain.

## Principles

- Money is always integer USD cents. No floats touch money, ever.
- Invalid input fails loudly with a stable error code. Nothing is
  silently clamped, defaulted, or skipped.
- Every mutation names its actor; anonymous writes are rejected.
- Dates and times are stored as ISO 8601 text in UTC unless a record
  explicitly carries a local yard date.
- The schema evolves through numbered, forward-only migrations.

## Status

Foundation release `v0.1.0`: package scaffold, typed errors, validated
configuration, the SQLite store, foundation migrations (users, audit,
settings), structured logging, metrics, health checks, and the CLI
skeleton (`init`, `health`, `version`, `healthcheck`). Domain modules
land in later slices on top of this base.
