#!/usr/bin/env python3
"""Repository hygiene: file size, trailing space, final newline.

Python files stay under ``--max-lines`` (default 500) so modules get
split instead of growing into monoliths. Text files must end with a
newline and carry no trailing whitespace or tab indentation in code.
"""

from __future__ import annotations

from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules"}
TEXT_SUFFIXES = {".py", ".md", ".toml", ".yml", ".yaml", ".txt", ".cfg"}


def iter_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix in TEXT_SUFFIXES:
            files.append(path)
    return files


def check_file(path: Path, max_lines: int) -> list[str]:
    problems: list[str] = []
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    if path.suffix == ".py" and len(lines) > max_lines:
        problems.append(f"{path}: {len(lines)} lines exceeds {max_lines}")
    if text and not text.endswith("\n"):
        problems.append(f"{path}: missing final newline")
    for number, line in enumerate(lines, start=1):
        if line != line.rstrip():
            problems.append(f"{path}:{number}: trailing whitespace")
        if path.suffix == ".py" and line.startswith("\t"):
            problems.append(f"{path}:{number}: tab indentation")
    return problems
