"""Cache manifest: which date ranges are fetched, and a content hash per stored file (SPEC §3.4, §10).

Coverage is stored as merged `[start, end]` session-date intervals per
`(dataset, symbol)`, including ranges that returned no data (a holiday, a symbol
that didn't trade yet), so they are never fetched again. Partition hashes let a
run record a data snapshot hash without re-reading the data (§10).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ACTIONS = "actions"  # the corporate actions' dataset: one file for all symbols

_SCHEMA = """
CREATE TABLE IF NOT EXISTS coverage (
    dataset TEXT NOT NULL,
    symbol  TEXT NOT NULL,
    start   TEXT NOT NULL,
    end     TEXT NOT NULL,
    PRIMARY KEY (dataset, symbol, start)
);
CREATE TABLE IF NOT EXISTS partitions (
    dataset    TEXT NOT NULL,
    symbol     TEXT NOT NULL,
    period     TEXT NOT NULL,
    sha256     TEXT NOT NULL,
    rows       INTEGER NOT NULL,
    bytes      INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (dataset, symbol, period)
);
"""


@dataclass(frozen=True)
class Partition:
    """One stored Parquet file."""

    dataset: str
    symbol: str
    period: str
    sha256: str
    rows: int
    bytes: int


def no_bar_name(dataset: str) -> str:
    """Manifest name under which `dataset`'s empty answers for a session of that same day are noted."""
    return f"no_bar/{dataset}"


def stored_path(root: Path, dataset: str, symbol: str, period: str) -> Path:
    """Where the file of a partition lies under the data folder."""
    if dataset == ACTIONS:
        return root / ACTIONS / "actions.parquet"
    return root / "bars" / dataset / f"symbol={symbol}" / f"{period}.parquet"


def merge_intervals(intervals: Iterable[tuple[date, date]]) -> list[tuple[date, date]]:
    """Merge overlapping or touching (consecutive-day) intervals."""
    out: list[tuple[date, date]] = []
    for start, end in sorted(intervals):
        if start > end:
            raise ValueError(f"interval start {start} after end {end}")
        if out and (start - out[-1][1]).days <= 1:
            if end > out[-1][1]:
                out[-1] = (out[-1][0], end)
        else:
            out.append((start, end))
    return out


def uncovered(days: Iterable[date], intervals: list[tuple[date, date]]) -> list[date]:
    """The days not inside any of the (merged, sorted) intervals."""
    return [d for d in days if not any(s <= d <= e for s, e in intervals)]


def gaps(start: date, end: date, intervals: list[tuple[date, date]]) -> list[tuple[date, date]]:
    """Calendar-day sub-ranges of `[start, end]` not covered by the (merged, sorted) intervals."""
    out: list[tuple[date, date]] = []
    cursor = start
    for s, e in intervals:
        if e < cursor:
            continue
        if s > end:
            break
        if s > cursor:
            out.append((cursor, min(end, s - timedelta(days=1))))
        cursor = max(cursor, e + timedelta(days=1))
        if cursor > end:
            return out
    if cursor <= end:
        out.append((cursor, end))
    return out


def runs(days: list[date], sessions: list[date]) -> list[tuple[date, date]]:
    """Group `days` into runs of consecutive entries of `sessions` (so a weekend doesn't split a run)."""
    position = {d: i for i, d in enumerate(sessions)}
    out: list[tuple[date, date]] = []
    for d in sorted(days):
        prev = out[-1][1] if out else None
        if prev is not None and d in position and prev in position and position[d] == position[prev] + 1:
            out[-1] = (out[-1][0], d)
        else:
            out.append((d, d))
    return out


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Manifest:
    """SQLite-backed coverage and partition records."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.guard: Callable[[str], None] = lambda _dataset: (
            None
        )  # raises for a lost one (`lost_files.block`)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path)
        try:
            with con:
                yield con
        finally:
            con.close()

    # ---------------------------------------------------------------- coverage
    def coverage(self, dataset: str, symbol: str) -> list[tuple[date, date]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT start, end FROM coverage WHERE dataset=? AND symbol=? ORDER BY start",
                (dataset, symbol),
            ).fetchall()
        return [(date.fromisoformat(s), date.fromisoformat(e)) for s, e in rows]

    def coverage_many(self, dataset: str, symbols: Iterable[str]) -> dict[str, list[tuple[date, date]]]:
        self.guard(dataset)
        wanted = set(symbols)
        out: dict[str, list[tuple[date, date]]] = {s: [] for s in wanted}
        with self._connect() as con:
            rows = con.execute(
                # one JSON parameter: no limit on the number of symbols, and one consistent read
                "SELECT symbol, start, end FROM coverage WHERE dataset=? "
                "AND symbol IN (SELECT value FROM json_each(?)) ORDER BY symbol, start",
                (dataset, json.dumps(list(wanted))),
            ).fetchall()
        for sym, s, e in rows:
            out[sym].append((date.fromisoformat(s), date.fromisoformat(e)))
        return out

    def symbols(self, dataset: str) -> list[str]:
        """Every symbol with fetched days in the dataset."""
        with self._connect() as con:
            rows = con.execute(
                "SELECT DISTINCT symbol FROM coverage WHERE dataset=? ORDER BY symbol", (dataset,)
            ).fetchall()
        return [r[0] for r in rows]

    def add_coverage(self, dataset: str, symbols: Iterable[str], start: date, end: date) -> None:
        """Record `[start, end]` as fetched for each symbol, merging with what's there."""
        with self._connect() as con:
            for symbol in symbols:
                rows = con.execute(
                    "SELECT start, end FROM coverage WHERE dataset=? AND symbol=?", (dataset, symbol)
                ).fetchall()
                existing = [(date.fromisoformat(s), date.fromisoformat(e)) for s, e in rows]
                merged = merge_intervals([*existing, (start, end)])
                con.execute("DELETE FROM coverage WHERE dataset=? AND symbol=?", (dataset, symbol))
                con.executemany(
                    "INSERT INTO coverage VALUES (?,?,?,?)",
                    [(dataset, symbol, s.isoformat(), e.isoformat()) for s, e in merged],
                )

    # ---------------------------------------------------------------- partitions
    def record_partition(self, part: Partition) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT OR REPLACE INTO partitions VALUES (?,?,?,?,?,?,?)",
                (
                    part.dataset,
                    part.symbol,
                    part.period,
                    part.sha256,
                    part.rows,
                    part.bytes,
                    datetime.now(UTC).isoformat(timespec="seconds"),
                ),
            )

    def partitions(self, dataset: str, symbols: Iterable[str] | None = None) -> list[Partition]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT dataset, symbol, period, sha256, rows, bytes FROM partitions "
                "WHERE dataset=? ORDER BY symbol, period",
                (dataset,),
            ).fetchall()
        parts = [Partition(*r) for r in rows]
        if symbols is None:
            return parts
        wanted = set(symbols)
        return [p for p in parts if p.symbol in wanted]

    def datasets(self) -> list[str]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT DISTINCT dataset FROM partitions UNION SELECT DISTINCT dataset FROM coverage"
            ).fetchall()
        return sorted(r[0] for r in rows)

    def stored_datasets(self) -> list[str]:
        """Datasets with at least one stored file (`datasets` also lists those without one)."""
        with self._connect() as con:
            rows = con.execute("SELECT DISTINCT dataset FROM partitions ORDER BY dataset").fetchall()
        return [r[0] for r in rows]

    def copy_to(self, target: Path) -> None:
        """A checked copy in one file, made with SQLite's own backup. It gets its name only when complete."""
        if target.exists():
            raise FileExistsError(f"{target} exists already")
        part = target.with_name(target.name + ".part")
        part.unlink(missing_ok=True)
        with self._connect() as con, closing(sqlite3.connect(part)) as copy:
            con.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise sqlite3.DatabaseError(f"the copy {part} is damaged")
        part.rename(target)

    def forget(self, chosen: Callable[[], list[str]], notes: Callable[[str], str]) -> list[str]:
        """Remove everything recorded about the datasets that `chosen` names, and about their `notes`, so that
        they are fetched again. `chosen` is asked under the write lock: nobody can add to them in between."""
        with closing(sqlite3.connect(self.path, isolation_level=None)) as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                datasets = chosen()
                for name in [n for d in datasets for n in (d, notes(d))]:
                    for table in ("coverage", "partitions"):
                        con.execute(f"DELETE FROM {table} WHERE dataset=?", (name,))
            except BaseException:
                con.execute("ROLLBACK")
                raise
            con.execute("COMMIT")
        return datasets

    def dataset_bytes(self, dataset: str) -> int:
        with self._connect() as con:
            (total,) = con.execute(
                "SELECT COALESCE(SUM(bytes), 0) FROM partitions WHERE dataset=?", (dataset,)
            ).fetchone()
        return int(total)

    def summary(self) -> list[dict[str, object]]:
        """Per dataset: symbols covered, covered date range, partitions, rows and bytes stored."""
        with self._connect() as con:
            cov = {
                r[0]: r[1:]
                for r in con.execute(
                    "SELECT dataset, COUNT(DISTINCT symbol), MIN(start), MAX(end) "
                    "FROM coverage GROUP BY dataset"
                )
            }
            parts = {
                r[0]: r[1:]
                for r in con.execute(
                    "SELECT dataset, COUNT(*), SUM(rows), SUM(bytes) FROM partitions GROUP BY dataset"
                )
            }
        out: list[dict[str, object]] = []
        for ds in sorted(set(cov) | set(parts)):
            symbols, first, last = cov.get(ds, (0, None, None))
            n_parts, rows, size = parts.get(ds, (0, 0, 0))
            out.append(
                {
                    "dataset": ds,
                    "symbols": symbols,
                    "first": first,
                    "last": last,
                    "partitions": n_parts,
                    "rows": rows or 0,
                    "bytes": size or 0,
                }
            )
        return out

    def snapshot_hash(self, dataset: str, symbols: Iterable[str] | None = None) -> str:
        """One hash over the per-partition hashes: changes if any stored file changes (§10)."""
        h = hashlib.sha256()
        for p in self.partitions(dataset, symbols):
            h.update(f"{p.dataset}|{p.symbol}|{p.period}|{p.sha256}\n".encode())
        return h.hexdigest()
