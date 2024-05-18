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
skeleton (`init`, `health`, `version`, `healthcheck`).

Stables, paddocks, and turnout (migrations 20–24) are built on top:
boxes with derived occupancy and half-open assignments, paddocks
with hard horse capacity, turnout groups, and out/in sessions with
member snapshots, plus occupancy/metrics/health reporting. See
[docs/yard.md](docs/yard.md). `horse_id` is a plain integer until
the horses domain lands; the convention is documented there.

## Quick start

Requires Python 3.10 or newer.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
hoofline --db yard.db init
hoofline --db yard.db health
hoofline version
```

Every command accepts `--db PATH` (or the `HOOFLINE_DB` environment
variable) and `--json` for machine-readable output on stdout. Human
output goes to stdout as plain text; structured logs go to stderr as
JSON, so piping stdout never mixes log lines into data.

## Exit codes

| Code | Meaning |
| ---- | ------- |
| 0 | success |
| 1 | unexpected internal error |
| 2 | usage or validation error |
| 3 | record not found |
| 4 | conflict with existing state |
| 5 | permission denied |
| 6 | database or storage error |
| 7 | configuration error |

## Architecture

```
src/hoofline/
  errors.py         typed errors, stable codes, exit codes
  validation.py     text/int/money/date/actor validators
  config.py         HOOFLINE_* environment configuration
  records.py        timestamps, references, pagination, sorting
  store.py          SQLite, transactions, hash-chained audit log
  schema/           numbered migrations (foundation 1-9, yard 20-24)
  observability.py  structlog logging, metrics, health checks
  yard_common.py    shared yard helpers (paging, transitions, audit)
  boxes.py          boxes and derived occupancy
  assignments.py    horse-to-box assignments, overlap rules
  paddocks.py       paddocks and capacity
  turnout.py        turnout groups and membership
  turnout_sessions.py  turnout out/in sessions
  yard_report.py    occupancy, metrics, invariant health
  yard_cli.py       yard argparse wiring and text rendering
  yard_handlers.py  yard command handlers
  cli.py            argparse commands and exit-code mapping
tools/              checks library + duplication/hygiene/secrets CLIs
tests/              pytest suite mirroring the package layout
docs/yard.md        stables/paddocks/turnout design and CLI
```

Further domain modules (owners, horses, livery, feed, visits,
lessons, rotas, transport, competitions, tack, billing, reports)
land as services above this foundation, each with its own
migration block.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, quality gates, and
ground rules, and [SECURITY.md](SECURITY.md) for the trust boundary.
Licensed under the [MIT License](LICENSE).
