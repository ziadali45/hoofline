"""Check tools find planted problems and pass clean trees."""

from pathlib import Path

import check_duplication
import check_hygiene
import check_secrets


def test_duplication_finds_repeated_block(tmp_path: Path) -> None:
    block = "\n".join(f"value_{i} = {i}" for i in range(8)) + "\n"
    (tmp_path / "a.py").write_text(block, encoding="utf-8")
    (tmp_path / "b.py").write_text(block, encoding="utf-8")
    problems = check_duplication.find_duplicates(tmp_path, block=8)
    assert len(problems) == 1
    assert check_duplication.main([str(tmp_path), "--block", "8"]) == 1


def test_duplication_clean_tree(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    assert check_duplication.main([str(tmp_path)]) == 0


def test_hygiene_flags_whitespace_and_size(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1  \ny = 2", encoding="utf-8")
    problems = check_hygiene.check_file(tmp_path / "a.py", max_lines=500)
    assert any("trailing" in problem for problem in problems)
    assert any("final newline" in problem for problem in problems)
    (tmp_path / "big.py").write_text("x = 1\n" * 10, encoding="utf-8")
    assert check_hygiene.check_file(tmp_path / "big.py", max_lines=5)


def test_hygiene_clean_tree(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    assert check_hygiene.main([str(tmp_path)]) == 0


def test_secrets_flags_without_echoing_value(tmp_path: Path) -> None:
    secret = "AKIA" + "A" * 16
    (tmp_path / "config.txt").write_text(f"key = {secret}\n", encoding="utf-8")
    findings = check_secrets.scan_file(tmp_path / "config.txt")
    assert len(findings) == 1
    assert secret not in findings[0]
    assert check_secrets.main([str(tmp_path)]) == 1


def test_secrets_clean_tree(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("nothing to see\n", encoding="utf-8")
    assert check_secrets.main([str(tmp_path)]) == 0
