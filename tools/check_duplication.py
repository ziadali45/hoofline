#!/usr/bin/env python3
"""Fail when a block of normalized lines repeats across the repo.

Blocks of ``--block`` consecutive non-blank, non-comment lines are
hashed; the same hash in two places is reported. This keeps copy-
pasted logic visible so it gets extracted into a shared helper.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules"}
SUFFIXES = {".py"}


def iter_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix in SUFFIXES:
            files.append(path)
    return files


def normalized_lines(path: Path) -> list[tuple[int, str]]:
    lines: list[tuple[int, str]] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        text = " ".join(raw.strip().split())
        if text and not text.startswith("#"):
            lines.append((number, text))
    return lines


def find_duplicates(root: Path, block: int) -> list[str]:
    seen: dict[str, tuple[Path, int]] = {}
    problems: list[str] = []
    for path in iter_files(root):
        lines = normalized_lines(path)
        for index in range(len(lines) - block + 1):
            chunk = lines[index : index + block]
            digest = hashlib.sha256("\n".join(t for _, t in chunk).encode()).hexdigest()
            first = seen.get(digest)
            if first is None:
                seen[digest] = (path, chunk[0][0])
            elif first[0] != path or first[1] != chunk[0][0]:
                problems.append(
                    f"{path}:{chunk[0][0]} duplicates {first[0]}:{first[1]}"
                )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--block", type=int, default=8)
    args = parser.parse_args(argv)
    if args.block < 3:
        parser.error("--block must be at least 3")
    problems = find_duplicates(Path(args.root), args.block)
    for problem in problems:
        print(problem)
    if problems:
        print(f"duplication: {len(problems)} repeated blocks", file=sys.stderr)
        return 1
    print("duplication: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
