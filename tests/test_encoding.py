"""Every text file in the repo is valid UTF-8 (CI's `ruff format --check` refuses anything else).

A Latin-1 byte in a journal once broke CI on main while the local check passed; this catches it in
`pytest` everywhere.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TEXT_DIRS = ("walkforward", "tests", "docs", "configs")
TEXT_SUFFIXES = {".py", ".md", ".yaml", ".yml", ".toml", ".txt", ".json"}
ROOT_FILES = ("README.md", "pyproject.toml", "Makefile", "Dockerfile", "docker-compose.yml")


def text_files(root: Path = REPO_ROOT) -> list[Path]:
    files = [root / name for name in ROOT_FILES if (root / name).is_file()]
    for top in TEXT_DIRS:
        files += [p for p in sorted((root / top).rglob("*")) if p.is_file() and p.suffix in TEXT_SUFFIXES]
    return files


def not_utf8(paths: list[Path]) -> list[str]:
    bad = []
    for path in paths:
        try:
            path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as err:
            bad.append(f"{path}: byte {err.start}")
    return bad


def test_not_utf8_flags_latin1(tmp_path: Path) -> None:
    good, latin1 = tmp_path / "good.md", tmp_path / "bad.md"
    good.write_bytes("SPEC §2".encode())
    latin1.write_bytes(b"SPEC \xa72")
    assert not_utf8([good, latin1]) == [f"{latin1}: byte 5"]


def test_text_files_finds_suffixes(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("a")
    (tmp_path / "docs" / "b.parquet").write_bytes(b"\xff")
    (tmp_path / "README.md").write_text("r")
    assert text_files(tmp_path) == [tmp_path / "README.md", tmp_path / "docs" / "a.md"]


def test_repo_text_files_are_utf8() -> None:
    files = text_files()
    if not files:
        pytest.skip("no repo files")
    assert not_utf8(files) == []
