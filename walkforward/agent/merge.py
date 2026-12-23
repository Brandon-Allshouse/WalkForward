"""The agent's own experiments folder, and the trusted job that joins it to the main registry (SPEC §9.4).

The agent's container sees only `experiments/agent/`, never the main registry, run files or logs. Its trials
land in `experiments/agent/registry.db`. `merge_now` runs outside that container (the retrainer, hourly):

1. **In:** every new trial, launcher run, model version and run is added to `experiments/registry.db`, and
   the runs' files are copied. The table `agent_merges` there notes each merged row in the same transaction
   as the row itself, so a crash or a second pass neither loses nor doubles one.
2. **Out:** what the agent may know of the main registry is written into its own: all trials (their number and
   spread set the deflated Sharpe), the runs that end by the research cutoff, the registered main tests and
   their verdicts (research data only), the launcher's spend. The added corporate actions a run recorded are
   left out: they can name reserved companies. A trial that ends later keeps its place in the count, but its
   name, parameters and result are blank. Holdout looks, promotions, challengers' clocks and run files are
   never written.

Everything in the agent's folder is untrusted (`untrusted.py`). Each row is checked first: an unusable trial
still counts, without its result; other unusable rows stay out. Both are reported. Only people register
main tests (SPEC §7.2), and a stored research pass can lead to a promotion: such rows are never merged. Saved
models (pickles) stay where they are.

Rows from the main registry have negative ids in the agent's, its own have 1, 2, 3, ... A row the agent
deletes after the merge comes back with the next pass. Deleting one before leaves a gap in the ids, which is
reported; an agent that also edits SQLite's own id counter, or stores a trial as not counted, can still hide
one from the count (the second is reported). The launcher refuses to start without a
recent pass (`history_problem`).
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

from walkforward.agent.untrusted import (
    CLOCK_TOLERANCE,
    LOCK_WAIT_SECONDS,
    MAX_FILE_BYTES,
    MergeError,
    fault,
    open_untrusted,
)
from walkforward.config import SystemConfig
from walkforward.research.registry import SCHEMA, Registry
from walkforward.research.splits import research_cutoff

FOLDER = "agent"  # inside the main experiments folder; docker-compose.yml mounts it as the agent's own
OFFSET = 10**12  # main id - OFFSET = its id in the agent's registry: negative, in the same order
MAX_AGE = timedelta(hours=24)  # of the last pass, for a run to start
MAX_NEW_ROWS = 20_000  # of one table in one pass; the rest waits for the next
LEDGER = "agent_merges"
ADDED = "added_actions"  # a run's metric with the hand-kept actions it used (`research/runner.py`)
STATE = "agent_history"
CARRIED = {  # table -> its key and time stamp; in this order, `runs` last because it waits for files
    "trials": ("id", "created_at"),
    "agent_runs": ("id", "started_at"),
    "model_versions": ("version", "created_at"),
    "runs": ("run_id", "created_at"),
}
STUDIES = ("studies", "study_results")  # the agent may read them: their samples end by the cutoff
# written by people and trusted jobs, never by the agent
NEVER = ("holdout_queries", "promotions", "challenger_clocks", *STUDIES)
RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{8}")
HIDDEN = {
    "name": "(after the research cutoff)", "strategy": "", "params_json": "{}", "start": "", "end": "",
    "sharpe": None, "daily_sharpe": None, "total_return": None, "sessions": 0,
}  # fmt: skip
UNUSABLE = HIDDEN | {"name": "(unusable row)", "run_id": "", "kind": "backtest", "counted": 1}

Row = dict[str, Any]
Key = tuple[str, str]  # a row's id and time stamp: also unique after the agent's file was made anew


@dataclass
class MergeReport:
    added: dict[str, int] = field(default_factory=dict)
    copied: int = 0  # run folders
    problems: list[str] = field(default_factory=list)  # for a person; each is reported once

    def line(self) -> str:
        added = ", ".join(f"{n} {table}" for table, n in self.added.items() if n) or "nothing new"
        text = f"agent registry merged: {added}; {self.copied} run folders copied"
        return "; ".join([text, *self.problems])


@dataclass
class _Source:
    """The agent's registry at one moment: the keys of its own rows, and the new rows themselves."""

    keys: dict[str, list[Key]] = field(default_factory=dict)
    new: dict[str, list[tuple[Key, Row]]] = field(default_factory=dict)
    never: dict[str, list[Row]] = field(default_factory=dict)
    last_ids: dict[str, int] = field(default_factory=dict)
    unknown: list[str] = field(default_factory=list)  # other tables with rows
    created: str = ""  # when this file got its history; empty: never (new, or made anew by the agent)


# ---------------------------------------------------------------- SQLite
@contextmanager
def _open_main(path: Path) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(path, timeout=LOCK_WAIT_SECONDS, isolation_level=None)) as con:
        con.row_factory = sqlite3.Row
        yield con


@contextmanager
def _transaction(con: sqlite3.Connection, mode: str = "IMMEDIATE") -> Iterator[None]:
    con.execute(f"BEGIN {mode}")
    try:
        yield
    except BaseException:
        if con.in_transaction:  # an interrupted statement has ended it already
            con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def _rows(con: sqlite3.Connection, table: str, where: str = "1", *args: Any) -> list[Row]:
    return [dict(r) for r in con.execute(f"SELECT * FROM {table} WHERE {where}", args)]


def _columns(con: sqlite3.Connection, table: str) -> list[str]:
    return [str(r["name"]) for r in con.execute(f"PRAGMA table_info({table})")]


def _insert(con: sqlite3.Connection, table: str, row: Row) -> int:
    marks = ", ".join("?" * len(row))
    cur = con.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({marks})", (*row.values(),))
    return cur.lastrowid or 0


def _key(row: sqlite3.Row) -> Key:
    return str(row[0])[:200], str(row[1])[:40]


def _created(con: sqlite3.Connection) -> str:
    if not _columns(con, STATE):
        return ""
    row = con.execute(f"SELECT created_at FROM {STATE}").fetchone()
    return "" if row is None else str(row[0])[:40]


# ---------------------------------------------------------------- the ledger in the main registry
def _note(con: sqlite3.Connection, table: str, source_id: str, at: str, main_id: int) -> None:
    con.execute(f"INSERT OR REPLACE INTO {LEDGER} VALUES (?, ?, ?, ?)", (table, source_id, at, main_id))


def _merged(con: sqlite3.Connection, table: str) -> dict[Key, int]:
    """Row in the agent's registry -> id in the main one."""
    rows = con.execute(f"SELECT source_id, at, main_id FROM {LEDGER} WHERE tbl = ?", (table,))
    return {(str(r[0]), str(r[1])): int(r[2]) for r in rows}


def _news(con: sqlite3.Connection, table: str, what: str, at: str, count: int = 1) -> bool:
    """Is `count` of something wrong higher than already reported? A person hears of it once."""
    if count <= _merged(con, f"!{table}").get((what, at), 0):
        return False
    _note(con, f"!{table}", what, at, count)
    return True


def _done(con: sqlite3.Connection, table: str) -> dict[Key, int]:
    """The rows of a carried table that the main registry has."""
    key, at = CARRIED[table]
    if key == "id":
        return _merged(con, table)
    return {_key(r): 1 for r in con.execute(f"SELECT {key}, {at} FROM {table}")}


# ---------------------------------------------------------------- in: the agent's rows
def _read(db: Path, done: dict[str, dict[Key, int]]) -> _Source:
    src = _Source()
    if not db.exists():
        return src
    with open_untrusted(db) as con, _transaction(con, "DEFERRED"):
        src.created = _created(con)
        names = [str(r[0]) for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        for name in names:
            quoted = name.replace('"', '""')
            ours = (*CARRIED, *NEVER, STATE)
            if (name.lower() not in ours and not name.startswith("sqlite_")
                    and con.execute(f'SELECT 1 FROM "{quoted}" LIMIT 1').fetchone()):  # fmt: skip
                src.unknown.append(name[:80])
        there = {n.lower() for n in names}
        for table, (key, at) in CARRIED.items():
            if table not in there:
                continue
            own = "WHERE id > 0 ORDER BY id" if key == "id" else ""
            src.keys[table], src.new[table] = [], []
            for r in con.execute(f"SELECT {key}, {at}, rowid FROM {table} {own}").fetchall():
                src.keys[table].append(_key(r))
                if _key(r) not in done[table] and len(src.new[table]) < MAX_NEW_ROWS:
                    try:  # by rowid: a key that is NULL or no valid text finds nothing
                        [row] = _rows(con, table, "rowid = ?", r[2])
                    except sqlite3.DataError:  # a value over the size limit
                        row = {}  # `fault` refuses it
                    src.new[table].append((_key(r), row))
        for table in NEVER:
            src.never[table] = _rows(con, table, f"1 LIMIT {MAX_NEW_ROWS}") if table in there else []
        if "sqlite_sequence" in there:
            src.last_ids = {
                str(r[0]): int(r[1]) for r in con.execute("SELECT name, seq FROM sqlite_sequence")
            }
    return src


def _listed(rows: list[str]) -> str:
    return f"{len(rows)} (first: {rows[0]})"


def _add_numbered(
    con: sqlite3.Connection, table: str, src: _Source, report: MergeReport, now: datetime
) -> None:
    """New trials or launcher runs, each noted in the same transaction."""
    done, columns = _merged(con, table), [c for c in _columns(con, table) if c != "id"]
    bad, uncounted, clipped = [], [], []
    for key, source in src.new[table]:
        if key in done:  # by a pass that ran at the same time
            continue
        wrong, main_id = fault(table, source, columns, now), 0
        row: Row = {c: source.get(c) for c in columns}
        if table == "trials":
            row["author"] = "agent"
            if wrong:
                row |= UNUSABLE | {"created_at": now.isoformat(timespec="seconds")}
            elif not row["counted"] and row["kind"] != "diagnostic":
                uncounted.append(f"id {key[0]}, {row['kind']} of {row['strategy']!a}")
        elif not wrong and source["cost_usd"] < 0:
            row["cost_usd"] = 0.0
            clipped.append(f"id {key[0]}")
        if wrong:
            bad.append(f"id {key[0]}, column {wrong}")
        if table == "trials" or not wrong:
            main_id = _insert(con, table, row)
            report.added[table] = report.added.get(table, 0) + 1
        _note(con, table, *key, main_id)
    if bad:
        fate = "counted without their results" if table == "trials" else "not merged"
        report.problems.append(f"unusable rows of {table}, {fate}: {_listed(bad)}")
    if uncounted:
        report.problems.append(
            f"trials stored as not counted, right only for a benchmark or a control: {_listed(uncounted)}"
        )
    if clipped:
        report.problems.append(f"agent_runs with a negative cost, taken as 0: {_listed(clipped)}")
    gone = src.last_ids.get(table, 0) - len(src.keys[table])
    if _news(con, table, "deleted", src.created, gone):
        report.problems.append(
            f"{gone} rows of {table} were deleted from the agent's registry; any deleted before a merge are "
            "not counted"
        )


def _add_named(
    con: sqlite3.Connection, table: str, src: _Source, report: MergeReport, now: datetime, folder: Path,
    runs_dir: Path,
) -> None:  # fmt: skip
    """New runs or model versions. One that is refused is looked at again in each pass. The files are copied
    before the registry is locked. If another pass adds the same row meanwhile, this one fails; the next
    finds it there."""
    known, columns = {k[0] for k in _done(con, table)}, _columns(con, table)
    waiting = {
        str(r[0])
        for r in con.execute(
            "SELECT main_test FROM studies WHERE study NOT IN (SELECT study FROM study_results)"
        )
    }
    rows, refused = [], []
    for (name, at), source in src.new[table]:
        wrong, why = fault(table, source, columns, now), ""
        if name in known:
            why = "the main registry holds another one"
        elif wrong:
            why = f"column {wrong} is unusable"
        elif table == "runs" and source["name"] in waiting:
            why = "it has the name of a registered main test that has not run"
        elif table == "runs":
            row = {c: source[c] for c in columns}
            row |= {"author": "agent", "report_path": ""}  # the report stays in the agent's clone
            try:
                row["artifacts_path"] = _files(row, folder, runs_dir, report)
            except (MergeError, OSError) as exc:  # too large, unreadable, no space: the other runs go on
                why = str(exc)
        else:
            row = {c: source[c] for c in columns} | {"path": (folder / "models" / name).as_posix()}
        if why:
            refused.append((name, at, why))
        else:
            rows.append(row)
    with _transaction(con):
        for row in rows:
            _insert(con, table, row)
        new = [f"{name[:60]!a}, {why}" for name, at, why in refused if _news(con, table, name, at)]
    report.added[table] = len(rows)
    if new:
        report.problems.append(f"rows of {table} not merged: {_listed(new)}")


def _files(row: Row, folder: Path, runs_dir: Path, report: MergeReport) -> str:
    """Where the main registry finds the run's files: a copy, or the agent's folder for a model's."""
    version = PurePosixPath(row["artifacts_path"])
    if version.parent.name == "models" and version.name not in ("", ".."):
        return (folder / "models" / version.name).as_posix()
    if not RUN_ID.fullmatch(row["run_id"]):
        return ""
    report.copied += _copy_run(folder / "runs" / row["run_id"], runs_dir / row["run_id"])
    return (runs_dir / str(row["run_id"])).as_posix()


def _copy_run(source: Path, dest: Path) -> bool:
    """Copy one run's files, whole or not at all. Not again, and never through a link."""
    if dest.exists() or source.parent.is_symlink() or source.is_symlink() or not source.is_dir():
        return False
    files = [p for p in sorted(source.iterdir()) if p.is_file() and not p.is_symlink()]
    if sum(p.stat().st_size for p in files) > MAX_FILE_BYTES:
        raise MergeError(f"the files in {source} are larger than {MAX_FILE_BYTES:,} bytes")
    part = dest.with_name(f".{dest.name}.part")
    shutil.rmtree(part, ignore_errors=True)  # of an interrupted pass
    part.mkdir(parents=True)
    for path in files:
        shutil.copyfile(path, part / path.name)
    part.rename(dest)
    return True


def _refuse(con: sqlite3.Connection, src: _Source, report: MergeReport) -> None:
    """Report what never enters the main registry."""
    for table, rows in src.never.items():
        known = {r["study"]: r for r in _rows(con, table)} if table in STUDIES else {}
        odd = sum(known.get(str(r.get("study"))) != r for r in rows)
        if _news(con, table, "refused", src.created, odd):
            report.problems.append(f"the agent wrote {odd} rows into {table}: not merged")
    new = [ascii(name) for name in src.unknown if _news(con, "unknown", name, src.created)]
    if new:
        report.problems.append(f"unknown tables in the agent's registry, skipped: {_listed(new)}")


# ---------------------------------------------------------------- out: what the agent may know
def _history(con: sqlite3.Connection, table: str, own: set[int], cutoff: date) -> dict[int, Row]:
    out = {}
    for row in _rows(con, table):
        if row["id"] in own:
            continue
        if table == "trials" and str(row["end"])[:10] > cutoff.isoformat():
            row.update(HIDDEN)
        row["id"] -= OFFSET
        out[row["id"]] = row
    return out


def _public(metrics: str) -> str:
    """A run's metrics without the added corporate actions it used; others unchanged."""
    if ADDED not in metrics:
        return metrics
    return json.dumps({k: v for k, v in json.loads(metrics).items() if k != ADDED})


def _refresh(db: Path, main: sqlite3.Connection, cutoff: date, now: datetime) -> None:
    """Bring the main registry's rows in the agent's up to date, in one transaction."""
    with open_untrusted(db) as con:
        con.executescript(SCHEMA)  # a new file, or a table the agent dropped
        con.execute("PRAGMA secure_delete = ON")  # what is replaced doesn't stay in the file's free space
        with _transaction(con):
            for table in ("trials", "agent_runs"):
                at, shared = CARRIED[table][1], set(_columns(con, table))
                present = {_key(r) for r in con.execute(f"SELECT id, {at} FROM {table} WHERE id > 0")}
                own = {main_id for key, main_id in _merged(main, table).items() if key in present}
                wanted = {
                    i: {c: v for c, v in row.items() if c in shared}
                    for i, row in _history(main, table, own, cutoff).items()
                }
                there = {r["id"]: r for r in _rows(con, table, "id <= 0")}
                stale = [i for i, row in there.items() if wanted.get(i) != row]
                con.executemany(f"DELETE FROM {table} WHERE id = ?", [(i,) for i in stale])
                for i, row in wanted.items():
                    if there.get(i) != row:
                        _insert(con, table, row)
            shared, known = set(_columns(con, "runs")), {r[0] for r in con.execute("SELECT run_id FROM runs")}
            for row in _rows(main, "runs", "holdout = 0 AND substr(end, 1, 10) <= ?", cutoff.isoformat()):
                public = _public(row["metrics_json"])
                if row["run_id"] not in known:
                    row |= {"artifacts_path": "", "report_path": "", "metrics_json": public}
                    _insert(con, "runs", {c: v for c, v in row.items() if c in shared})
                elif public != row["metrics_json"]:  # from an older version; the agent's own have a path
                    con.execute(
                        "UPDATE runs SET metrics_json = ? "
                        "WHERE run_id = ? AND artifacts_path = '' AND metrics_json != ?",
                        (public, row["run_id"], public),
                    )
            for table, also in zip(STUDIES, ("main_test", "study"), strict=True):  # what must be unique
                for row in _rows(main, table):
                    if not con.execute(  # there already, or in the way of a made-up one
                        f"SELECT 1 FROM {table} WHERE study = ? OR {also} = ?", (row["study"], row[also])
                    ).fetchone():
                        _insert(con, table, row)
            created, at = _created(con), now.isoformat(timespec="seconds")
            con.execute(
                f"CREATE TABLE IF NOT EXISTS {STATE} (created_at TEXT NOT NULL, refreshed_at TEXT NOT NULL)"
            )
            con.execute(f"DELETE FROM {STATE}")
            con.execute(f"INSERT INTO {STATE} VALUES (?, ?)", (created or at, at))


def history_problem(db: Path, now: datetime) -> str | None:
    """Why a run must not start on this registry (None: it holds a recent history)."""
    try:
        if not db.exists():
            return f"{db} does not exist: the merge job has not run yet"
        with open_untrusted(db) as con:
            if not _created(con):
                return f"{db} has no history: the merge job has not run yet"
            text = str(con.execute(f"SELECT refreshed_at FROM {STATE}").fetchone()[0])[:40]
        age = now - datetime.fromisoformat(text)
    except (MergeError, OSError, sqlite3.Error, TypeError, ValueError) as exc:
        return f"the history in {db} can't be read: {exc}"
    if not -CLOCK_TOLERANCE <= age <= MAX_AGE:
        return f"the last merge with the main registry was at {text}: the job fails or the retrainer is down"
    return None


# ---------------------------------------------------------------- one pass
def merge_now(system: SystemConfig, today: date, now: datetime | None = None) -> MergeReport:
    """One pass, in and out. Raises if anything stays unmerged; the next pass tries again."""
    main_db, runs_dir, now = system.research.registry, system.research.runs_dir, now or datetime.now(UTC)
    if not main_db.exists():
        raise MergeError(f"no main registry at {main_db}")
    folder = main_db.parent / FOLDER
    folder.mkdir(exist_ok=True)
    db, report = folder / "registry.db", MergeReport()
    Registry(main_db)  # its present schema
    with _open_main(main_db) as main:
        main.execute(
            f"CREATE TABLE IF NOT EXISTS {LEDGER} (tbl TEXT NOT NULL, source_id TEXT NOT NULL, "
            "at TEXT NOT NULL, main_id INTEGER NOT NULL, PRIMARY KEY (tbl, source_id, at))"
        )
        # read first, then write: the agent's trials must not wait for a lock on the main registry
        src = _read(db, {table: _done(main, table) for table in CARRIED})
        for table in src.new:
            if CARRIED[table][0] == "id":
                with _transaction(main):
                    _add_numbered(main, table, src, report, now)
            else:
                _add_named(main, table, src, report, now, folder, runs_dir)
            if len(src.new[table]) == MAX_NEW_ROWS:
                report.problems.append(f"{MAX_NEW_ROWS} new rows of {table}: any more wait for the next pass")
        with _transaction(main):
            _refuse(main, src, report)
            seeded = (STATE, "") in _merged(main, STATE)
            if seeded and not src.created:
                report.problems.append(
                    "the agent's registry was deleted or made anew; trials since the last merge may be lost"
                )
        _refresh(db, main, research_cutoff(today, system.evaluator.research_cutoff_months), now)
        if not seeded:
            _note(main, STATE, STATE, "", 1)
    return report
