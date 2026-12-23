"""Copies of databases that are in use."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest

from tests.backup.conftest import add_order, add_trials
from walkforward.backup.crypt import BackupError
from walkforward.backup.databases import (
    copy_database,
    copy_untrusted,
    falls,
    is_database,
    is_sidecar,
)
from walkforward.research.registry import Registry


def test_a_copy_holds_what_is_only_in_the_wal(project: Path, tmp_path: Path) -> None:
    source = project / "data/live/xs/oms.sqlite"
    assert is_sidecar(source.with_name("oms.sqlite-wal"))
    assert not is_sidecar(project / "logs/alerts.log")
    plain = tmp_path / "plain.sqlite"
    plain.write_bytes(source.read_bytes())  # the naive copy misses the orders
    with closing(sqlite3.connect(plain)) as con:
        assert con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone() == (0,)
    counts = copy_database(source, tmp_path / "copy.sqlite", "orders", 5)
    assert counts == {"orders": 2, "transitions": 0, "fills": 0, "corrections": 0, "events": 0, "kv": 0}
    assert [p.name for p in tmp_path.glob("copy.sqlite*")] == ["copy.sqlite"]


def test_databases_are_known_by_their_content(tmp_path: Path) -> None:
    with closing(sqlite3.connect(tmp_path / "odd.bin")) as con, con:
        con.execute("CREATE TABLE t (x)")
    (tmp_path / "text.txt").write_text("SQLite")
    assert is_database(tmp_path / "odd.bin")
    assert is_database(tmp_path / "missing.db")
    assert not is_database(tmp_path / "text.txt")


def test_a_locked_database_stops_after_the_limit(project: Path, tmp_path: Path) -> None:
    source = project / "experiments/registry.db"
    with closing(sqlite3.connect(source, isolation_level=None)) as writer:
        writer.execute("BEGIN EXCLUSIVE")
        with pytest.raises(BackupError, match=r"registry stayed locked or busy for 0\.3 s"):
            copy_database(source, tmp_path / "copy.db", "registry", 0.3)
        writer.execute("ROLLBACK")
    assert copy_database(source, tmp_path / "copy.db", "registry", 5)["trials"] == 3


def test_a_growing_database_gives_a_sound_copy(project: Path, tmp_path: Path) -> None:
    source, stop = project / "data/live/xs/oms.sqlite", threading.Event()

    def trade() -> None:
        n = 0
        while not stop.is_set():
            add_order(source, f"g{n}", "new")
            n += 1

    writer = threading.Thread(target=trade)
    writer.start()
    try:
        counts = [copy_database(source, tmp_path / f"{i}.db", "orders", 20)["orders"] for i in range(5)]
    finally:
        stop.set()
        writer.join()
    assert counts == sorted(counts)
    assert counts[0] >= 2


def test_a_damaged_database_is_refused(project: Path, tmp_path: Path) -> None:
    source = project / "experiments/registry.db"
    add_trials(source, 2000)
    data = bytearray(source.read_bytes())
    for page in range(30, len(data) // 4096):
        data[page * 4096 : page * 4096 + 100] = b"\xff" * 100
    source.write_bytes(data)
    with pytest.raises(BackupError, match=r"registry (is damaged|can't be copied)"):
        copy_database(source, tmp_path / "copy.db", "registry", 5)
    (tmp_path / "text.db").write_text("not a database, but long enough to be read as one" * 100)
    with pytest.raises(BackupError, match="x can't be copied"):
        copy_database(tmp_path / "text.db", tmp_path / "copy2.db", "x", 5)
    with pytest.raises(BackupError, match="gone can't be copied"):
        copy_database(tmp_path / "gone.db", tmp_path / "copy3.db", "gone", 5)
    assert not (tmp_path / "gone.db").exists()


def test_the_agents_registry_is_opened_with_its_guards(tmp_path: Path) -> None:
    db = tmp_path / "registry.db"
    Registry(db)
    copy_untrusted(db, tmp_path / "copy.db", "agent", 5)
    assert is_database(tmp_path / "copy.db")
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("CREATE VIEW trap AS SELECT 1")
    with pytest.raises(BackupError, match=r"agent can't be copied: .*foreign view"):
        copy_untrusted(db, tmp_path / "copy2.db", "agent", 5)


def test_falls() -> None:
    before = {"r": {"trials": 10, "runs": 2, "kv": 5}, "o": {"orders": 1234}, "m": {"partitions": 9}}
    assert falls(before, {"r": {"trials": 10, "runs": 3, "kv": 0}, "o": {"orders": 1234}}) == []
    assert falls(before, {"r": {"trials": 9, "runs": 2}}) == [
        "r: trials fell from 10 to 9",
        "o: orders fell from 1,234 to 0",
    ]
    assert falls({}, before) == []


def test_corrections_of_an_order_book_never_fall() -> None:
    assert falls({"xs": {"corrections": 2}}, {"xs": {"corrections": 1}}) == [
        "xs: corrections fell from 2 to 1"
    ]
