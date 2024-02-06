"""Shared file walking and CLI plumbing for the repository checks."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", ".mypy_cache", ".ruff_cache"}


def iter_files(
    root: Path,
    *,
    suffixes: set[str] | None = None,
    skip_files: set[str] | None = None,
) -> list[Path]:
    """Sorted files under ``root``, skipping VCS/cache directories."""
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if not path.is_file():
            continue
        if suffixes is not None and path.suffix not in suffixes:
            continue
        if skip_files is not None and path.name in skip_files:
            continue
        files.append(path)
    return files


def report(name: str, problems: list[str]) -> int:
    """Print findings and return the tool exit code."""
    for problem in problems:
        print(problem)
    if problems:
        print(f"{name}: {len(problems)} problems", file=sys.stderr)
        return 1
    print(f"{name}: ok")
    return 0


def run(name: str, collect: Callable[[], list[str]]) -> int:
    """Run a check collector and report through the shared format."""
    return report(name, collect())


def collect_files(paths: list[Path], check: Callable[[Path], list[str]]) -> list[str]:
    """Apply a per-file check across ``paths``, flattening findings."""
    return [finding for path in paths for finding in check(path)]
