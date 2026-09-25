"""Repository checks: duplication, hygiene, and secrets.

One library behind the three ``check_*.py`` entry points so file
walking, reporting, and CLI plumbing exist exactly once. Findings
print file and line only; secret values are never echoed.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections.abc import Callable
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", ".mypy_cache", ".ruff_cache"}
TEXT_SUFFIXES = {".py", ".md", ".toml", ".yml", ".yaml", ".txt", ".cfg"}


def iter_files(
    root: Path, *, suffixes: set[str] | None = None, skip_files: set[str] | None = None
) -> list[Path]:
    """Sorted files under ``root``, skipping VCS/cache directories."""
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        skip = any(part in SKIP_DIRS or part.endswith(".egg-info") for part in path.parts)
        if skip or not path.is_file():
            continue
        if suffixes is not None and path.suffix not in suffixes:
            continue
        if skip_files is not None and path.name in skip_files:
            continue
        files.append(path)
    return files


def _report(name: str, problems: list[str]) -> int:
    for problem in problems:
        print(problem)
    if problems:
        print(f"{name}: {len(problems)} problems", file=sys.stderr)
        return 1
    print(f"{name}: ok")
    return 0


def _collect(paths: list[Path], check: Callable[[Path], list[str]]) -> list[str]:
    return [finding for path in paths for finding in check(path)]


def find_duplicates(root: Path, block: int) -> list[str]:
    """Repeated blocks of ``block`` normalized non-comment lines."""
    seen: dict[str, tuple[Path, int]] = {}
    problems: list[str] = []
    for path in iter_files(root, suffixes={".py"}):
        lines = [
            (number, " ".join(raw.strip().split()))
            for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if raw.strip() and not raw.strip().startswith("#")
        ]
        for index in range(len(lines) - block + 1):
            chunk = lines[index : index + block]
            digest = hashlib.sha256("\n".join(text for _, text in chunk).encode()).hexdigest()
            first = seen.setdefault(digest, (path, chunk[0][0]))
            if first != (path, chunk[0][0]):
                problems.append(f"{path}:{chunk[0][0]} duplicates {first[0]}:{first[1]}")
    return problems


def check_hygiene_file(path: Path, max_lines: int) -> list[str]:
    """File size, trailing whitespace, tabs, and final newline."""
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


_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE" + r" KEY-----")),
    ("bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}")),
    (
        "secret assignment",
        re.compile(
            r"(?i)\b(api[_-]?key|secret|password|passwd|token)\b\s*[:=]\s*[\"'][^\"'\s]{12,}[\"']"
        ),
    ),
)


def scan_secrets_file(path: Path) -> list[str]:
    """Possible credentials in one file, reported without the value."""
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    return [
        f"{path}:{number}: possible {label}"
        for number, line in enumerate(text.splitlines(), start=1)
        for label, pattern in _SECRET_PATTERNS
        if pattern.search(line)
    ]


def _parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("root", nargs="?", default=".")
    return parser


def duplication_main(argv: list[str] | None = None) -> int:
    parser = _parser("Fail when a block of normalized lines repeats.")
    parser.add_argument("--block", type=int, default=8)
    args = parser.parse_args(argv)
    if args.block < 3:
        parser.error("--block must be at least 3")
    return _report("duplication", find_duplicates(Path(args.root), args.block))


def hygiene_main(argv: list[str] | None = None) -> int:
    parser = _parser("File size, trailing space, and final newline checks.")
    parser.add_argument("--max-lines", type=int, default=500)
    args = parser.parse_args(argv)
    paths = iter_files(Path(args.root), suffixes=TEXT_SUFFIXES)
    return _report("hygiene", _collect(paths, lambda p: check_hygiene_file(p, args.max_lines)))


def secrets_main(argv: list[str] | None = None) -> int:
    args = _parser("Fail when committed text looks like a credential.").parse_args(argv)
    paths = iter_files(Path(args.root), skip_files={"check_secrets.py", "checks.py"})
    return _report("secrets", _collect(paths, scan_secrets_file))
