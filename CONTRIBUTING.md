# Contributing to Hoofline

## Setup

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

Python 3.10, 3.11, and 3.12 are supported and tested in CI.

## Before you commit

Run the same gates CI runs:

```bash
ruff check src tests tools
ruff format --check src tests tools
mypy src/hoofline tools
python tools/check_duplication.py .
python tools/check_hygiene.py .
python tools/check_secrets.py .
pytest --cov=src/hoofline --cov-report=term-missing
```

## Ground rules

- Money is integer USD cents. Floats never touch money.
- Invalid input raises a typed error with a stable code; nothing is
  silently clamped, defaulted, or skipped.
- Every mutation names its actor and writes an audit entry in the
  same transaction.
- SQL values are always bound parameters. Sort fields go through an
  allow-list, never into SQL text.
- Migrations are numbered, forward-only, and immutable once shipped.
  New domain areas take the next free block of five.
- Keep files under 500 lines; split a module before it grows past
  roughly 300.
- Commits are small and conventional: `feat(scope): ...`,
  `fix(scope): ...`, `test(scope): ...`, `refactor(scope): ...`,
  `docs: ...`, `ci: ...`, `build: ...`, `chore: ...`.
- Every behavior change ships with tests in the same commit or the
  next one.
