"""Restores: a real round trip, and never over anything."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from tests.backup.conftest import CONTAINER, PASSWORD, SECRETS, SUNDAY
from walkforward.backup import restore as module
from walkforward.backup.archive import Archive
from walkforward.backup.crypt import BackupError
from walkforward.backup.job import run_backup
from walkforward.backup.restore import _survives, check_target, restore
from walkforward.config import SystemConfig


@pytest.fixture
def archive(system: SystemConfig, project: Path) -> Archive:
    return run_backup(system, SECRETS, root=project, environ=CONTAINER, now=lambda: SUNDAY).archive


def put_back(archive: Archive, target: Path, project: Path, password: str = PASSWORD, **kw: Any) -> list[str]:
    return restore(archive, password, target, root=project, now=lambda: SUNDAY, environ={}, **kw)[1]


def test_round_trip(archive: Archive, project: Path, tmp_path: Path) -> None:
    target = tmp_path / "back"
    lines = put_back(archive, target, project)
    assert lines == [
        "data/live/xs/oms.sqlite: 1 open orders at the time of the backup",
        "  submitted: buy 5 SPY of 2026-12-31 (a2)",
    ]
    for name in ("logs/alerts.log", "data/live/xs/strategy_state.pkl", "data/reserve/assignment.parquet"):
        assert (target / name).read_bytes() == (project / name).read_bytes()
    for name, table, rows in (
        ("experiments/registry.db", "trials", 3),
        ("experiments/agent/registry.db", "trials", 3),
        ("data/live/xs/oms.sqlite", "orders", 2),
    ):
        with closing(sqlite3.connect(target / name)) as con:
            assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (rows,)
    assert (target / "data/live/STOP").read_text(encoding="utf-8").startswith("restored from walkforward-")
    assert not (project / "data/live/STOP").exists()
    everything = b"".join(p.read_bytes() for p in target.rglob("*") if p.is_file())
    assert b"never" not in everything  # .env, keys and credentials were left out


def test_only_into_an_empty_folder_elsewhere(archive: Archive, project: Path, tmp_path: Path) -> None:
    used = tmp_path / "used"
    used.mkdir()
    (used / "mine.txt").write_text("keep")
    with pytest.raises(BackupError, match="not an empty folder"):
        put_back(archive, used, project)
    with pytest.raises(BackupError, match="not an empty folder"):
        put_back(archive, used / "mine.txt", project)
    assert [p.name for p in used.iterdir()] == ["mine.txt"]
    for target in (project, project / "data", project / "new", tmp_path):
        with pytest.raises(BackupError, match="in or around the project"):
            put_back(archive, target, project)
    assert not (project / "new").exists()


def test_a_folder_inside_the_container_is_refused(project: Path, tmp_path: Path) -> None:
    with pytest.raises(BackupError, match="would be lost with it"):
        check_target(tmp_path / "x", project, CONTAINER, lambda p: False)
    check_target(tmp_path / "x", project, CONTAINER, lambda p: True)
    assert not _survives(tmp_path / "x")


def test_wrong_password_or_damage_writes_nothing(archive: Archive, project: Path, tmp_path: Path) -> None:
    target = tmp_path / "back"
    with pytest.raises(BackupError, match="wrong password"):
        put_back(archive, target, project, "another-Password-9-entirely")
    data = archive.path.read_bytes()
    for bad in (data[:-100], data[:5000] + bytes([data[5000] ^ 1]) + data[5001:]):
        archive.path.write_bytes(bad)
        with pytest.raises(BackupError, match="damaged"):
            put_back(archive, target, project)
    assert not target.exists()


def test_too_little_space_and_a_failure_halfway(
    archive: Archive, project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(BackupError, match="too little space"):
        put_back(archive, tmp_path / "small", project, free_bytes=lambda p: 10)
    monkeypatch.setattr(module, "count_rows", lambda con: {"orders": 1})
    with pytest.raises(BackupError, match=r"NOT complete, delete that folder: .*other rows"):
        put_back(archive, tmp_path / "back", project)


def test_an_archive_without_order_books(
    archive: Archive, project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "LIVE", "nowhere")
    assert put_back(archive, tmp_path / "back", project) == []
