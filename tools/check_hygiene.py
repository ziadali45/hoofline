#!/usr/bin/env python3
"""Repository hygiene: file size, trailing space, final newline.

Python files stay under ``--max-lines`` (default 500) so modules get
split instead of growing into monoliths. Text files must end with a
newline and carry no trailing whitespace or tab indentation in code.
"""

from __future__ import annotations

import argparse
import sys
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--max-lines", type=int, default=500)
    args = parser.parse_args(argv)
    problems: list[str] = []
    for path in iter_files(Path(args.root)):
        problems.extend(check_file(path, args.max_lines))
    for problem in problems:
        print(problem)
    if problems:
        print(f"hygiene: {len(problems)} problems", file=sys.stderr)
        return 1
    print("hygiene: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
