"""Copies of live SQLite databases: SQLite's own backup, checked, with row counts.

Copying the file alone would miss what is still in its `-wal` file and could catch a half-written page. The
backup API takes the database's locks, and those only work between containers (`data/container.py`), so the
job runs in one. It copies in short steps and starts again when somebody writes in between; writers never
wait long. A database that stays locked or busy for longer than the time limit stops the backup.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path

from walkforward.agent.untrusted import MergeError, open_untrusted
from walkforward.backup.crypt import BackupError

Counts = dict[str, int]  # rows by table

SQLITE_MAGIC = b"SQLite format 3\x00"
SUFFIXES = (".db", ".sqlite", ".sqlite3")
SIDECARS = ("-wal", "-shm", "-journal")
STEP_PAGES = 2000  # 8 MB at a time
STEP_PAUSE_SECONDS = 0.05
BUSY_SECONDS = 1.0  # SQLite's own wait inside one step

# Rows are only ever added to these: the registry's evidence and the order books. A smaller count than in the
# last backup means that data was lost or an old file was put back.
NEVER_FALL = frozenset(
    {
        "runs", "trials", "holdout_queries", "model_versions", "agent_runs", "promotions", "studies",
        "study_results", "challenger_clocks", "orders", "transitions", "fills", "events",
        "corrections",
    }
)  # fmt: skip


def is_database(path: Path) -> bool:
    if path.suffix in SUFFIXES:
        return True
    with path.open("rb") as fh:
        return fh.read(len(SQLITE_MAGIC)) == SQLITE_MAGIC


def is_sidecar(path: Path) -> bool:
    """A database's helper file: its content is in the copy that SQLite makes."""
    return any(path.name.endswith(s) and path.with_name(path.name.removesuffix(s)).exists() for s in SIDECARS)


def connect(path: Path, mode: str) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True, timeout=BUSY_SECONDS)


def _backup(source: sqlite3.Connection, target: Path, name: str, timeout: float) -> None:
    end = time.monotonic() + timeout

    def watch(status: int, _remaining: int, _total: int) -> None:
        if status != sqlite3.SQLITE_DONE and time.monotonic() > end:
            raise BackupError(f"{name} stayed locked or busy for {timeout:g} s")

    with closing(sqlite3.connect(target)) as copy:
        source.backup(copy, pages=STEP_PAGES, progress=watch, sleep=STEP_PAUSE_SECONDS)
        copy.execute("PRAGMA journal_mode=DELETE")  # one complete file, without a -wal beside it


def check(con: sqlite3.Connection, name: str) -> None:
    found = con.execute("PRAGMA integrity_check").fetchone()
    if found is None or found[0] != "ok":
        raise BackupError(f"{name} is damaged (SQLite's integrity check failed)")


def count_rows(con: sqlite3.Connection) -> Counts:
    names = con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
    quoted = {str(n): str(n).replace('"', '""') for (n,) in names.fetchall()}
    return {n: int(con.execute(f'SELECT COUNT(*) FROM "{q}"').fetchone()[0]) for n, q in quoted.items()}


def copy_database(source: Path, target: Path, name: str, timeout: float) -> Counts:
    """A checked copy of `source` as of now, and its row counts."""
    try:
        with closing(connect(source, "rw")) as con:  # rw, or a WAL database without its -shm can't be read
            _backup(con, target, name, timeout)
        with closing(connect(target, "ro")) as copy:
            check(copy, name)
            return count_rows(copy)
    except sqlite3.Error as exc:
        raise BackupError(f"{name} can't be copied: {exc}") from exc


def copy_untrusted(source: Path, target: Path, name: str, timeout: float) -> None:
    """The same for the registry that the research agent can write: opened only with its guards."""
    try:
        with open_untrusted(source) as con:
            _backup(con, target, name, timeout)
        with open_untrusted(target) as copy:
            check(copy, name)
    except (MergeError, sqlite3.Error) as exc:
        raise BackupError(f"{name} can't be copied: {exc}") from exc


def falls(before: Mapping[str, Counts], now: Mapping[str, Counts]) -> list[str]:
    """Where a table that only grows holds fewer rows than in the last backup, or is gone."""
    out = []
    for name, tables in before.items():
        for table in sorted(NEVER_FALL & tables.keys()):
            rows = now.get(name, {}).get(table, 0)
            if rows < tables[table]:
                out.append(f"{name}: {table} fell from {tables[table]:,} to {rows:,}")
    return out
