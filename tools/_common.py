"""Shared file walking for the repository check tools."""

from __future__ import annotations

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
