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

The product principles in the README (integer cents, loud failures,
named actors, bound SQL, immutable migrations) are also contribution
rules. In addition:

- New domain areas take the next free migration block of five.
- Keep files under 500 lines; split a module before it grows past
  roughly 300.
- Commits are small and conventional (`feat`, `fix`, `test`,
  `refactor`, `docs`, `ci`, `build`, `chore`).
- Every behavior change ships with tests in the same commit or the
  next one.
