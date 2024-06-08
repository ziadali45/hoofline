# Changelog

All notable changes to Hoofline are documented here. The format
follows Keep a Changelog, and versions follow Semantic Versioning.

## [Unreleased]

### Added

- Feed, hay, and bedding stock (migrations 35-39): stock items with
  `STK-` references, a signed movement ledger (receipt, issue, waste,
  adjustment) that can never drive on-hand negative, weighted average
  cost in integer USD cents, and reorder lists where equality with
  the reorder level counts.
- Per-horse feed plans (`draft -> active -> superseded`, one active
  per horse) and idempotent `feed issue-day` generation per
  (plan, date, item) in a single transaction.
- Stock counts that record expected quantity and variance, creating
  an adjustment movement instead of editing history.
- `stock` and `feed` CLI commands with `--json` mirroring text
  output, stock health check, and `metrics.stock` in health reports.

## [0.1.0] - 2024-12-28

### Added

- Package scaffold with `pyproject.toml`, MIT license, editorconfig,
  CI (ruff, format, mypy strict, duplication, hygiene, secrets,
  coverage, pip-audit on Python 3.10-3.12), Dockerfile, and compose.
- Typed errors with stable codes and exit codes 0-7.
- Environment configuration (`HOOFLINE_*`) with loud validation.
- SQLite store: WAL, foreign keys, busy timeout, `0600` file,
  explicit `BEGIN IMMEDIATE` transactions, bound parameters.
- Numbered migrations, foundation block: users, hash-chained audit
  log, settings; checksum drift is detected on every run.
- Shared validation, record metadata, pagination, and sort helpers.
- Structured JSON logging to stderr, in-process metrics, and health
  checks (database integrity, schema version, disk space).
- CLI skeleton: `init`, `health`, `healthcheck`, `version`, with
  `--db` and `--json` globals and actor-attributed init.
- Repository check tools: duplication, hygiene, and secrets.
