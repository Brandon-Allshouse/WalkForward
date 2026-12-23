"""Reading the registry that the research agent can write (SPEC §9.4): nothing in it is trusted.

`open_untrusted` accepts only real tables and the registry's own triggers, limits file size, value size and
time, and refuses links. `fault` says what is wrong with a row before it may enter the main registry, whose
readers (trial spread, leaderboard, promotion review) expect sound numbers, dates and JSON.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing, contextmanager, suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from re import compile as regex
from typing import Any

from walkforward.research.registry import RUN_KINDS, SCHEMA, TRIAL_KINDS

MAX_FILE_BYTES = 300_000_000  # the main registry held 27,000 trials in 11 MB on 2026-12-22
MAX_VALUE_BYTES = 5_000_000  # a run's config took 29 kB at most
MAX_JSON_DEPTH = 100  # SQLite stops at 1000 or later, a run's config needs fewer than ten
TIME_LIMIT_SECONDS = 120.0  # for all work on one connection; a normal pass takes under a second
LOCK_WAIT_SECONDS = 30.0  # both databases have other writers
CLOCK_TOLERANCE = timedelta(minutes=10)
JOURNAL_MAGIC = bytes.fromhex("d9d505f920a163d7")  # at a journal's end: it names a second file
SAFE_NAME = regex(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,150}")  # becomes part of a path

Row = Mapping[str, Any]
Check = Callable[[Any], bool]


class MergeError(RuntimeError):
    """The agent's registry can't be used as it is; nothing in it was dropped."""


# ---------------------------------------------------------------- the file
def _own_schema() -> dict[str, str]:
    """The registry's own triggers and indexes, by name."""
    with closing(sqlite3.connect(":memory:")) as con:
        con.executescript(SCHEMA)
        rows = con.execute("SELECT name, sql FROM sqlite_master WHERE type != 'table' AND sql IS NOT NULL")
        return {str(name): str(sql) for name, sql in rows}


def _check_file(db: Path) -> None:
    journal = db.with_name(db.name + "-journal")
    for path in (db.parent, db, journal, db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
        if path.is_symlink():  # it would lead the merge job, which sees everything, out of the folder
            raise MergeError(f"{path} is a link")
        with suppress(FileNotFoundError):  # the journal comes and goes with each write of the agent
            if path != db.parent and path.stat().st_size > MAX_FILE_BYTES:
                raise MergeError(f"{path} is larger than {MAX_FILE_BYTES:,} bytes")
    tail = b""
    with suppress(FileNotFoundError):
        tail = journal.read_bytes()[-len(JOURNAL_MAGIC) :]
    if tail == JOURNAL_MAGIC:
        raise MergeError(f"{journal} refers to another file: the registry never writes such a journal")


def _check_schema(con: sqlite3.Connection) -> None:
    """A view or a trigger could hold an endless query or change what is written."""
    own = _own_schema()
    for kind, name, sql in con.execute("SELECT type, name, sql FROM sqlite_master"):
        if kind == "table":
            ok = not str(sql).upper().startswith("CREATE VIRTUAL")
        else:
            ok = sql is None or own.get(str(name)) == sql  # None: the index behind a key
        if not ok:
            raise MergeError(f"it holds a foreign {kind}: {str(name)[:80]!a}")


@contextmanager
def open_untrusted(db: Path) -> Iterator[sqlite3.Connection]:
    """A connection to the agent's registry that can't hang, lead elsewhere or run foreign SQL."""
    _check_file(db)
    end = time.monotonic() + TIME_LIMIT_SECONDS
    with closing(sqlite3.connect(db, timeout=LOCK_WAIT_SECONDS, isolation_level=None)) as con:
        con.row_factory = sqlite3.Row
        con.text_factory = lambda raw: raw.decode("utf-8", "replace")
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
        con.set_progress_handler(lambda: time.monotonic() > end, 10_000)
        con.execute("PRAGMA trusted_schema = OFF")
        try:
            _check_schema(con)
            yield con
        except (MergeError, sqlite3.Error) as exc:
            late = "interrupted" in str(exc)
            why = f"it took over {TIME_LIMIT_SECONDS:g} s" if late else exc
            raise MergeError(f"work on {db} stopped: {why}") from exc


# ---------------------------------------------------------------- its rows
def _text(value: Any) -> bool:
    return isinstance(value, str) and len(value) <= 1000


def _name(value: Any) -> bool:
    return SAFE_NAME.fullmatch(value) is not None


def _number(low: float, high: float) -> Check:
    return lambda v: isinstance(v, int | float) and low <= v <= high  # false for nan


def _or_none(check: Check) -> Check:
    return lambda v: v is None or check(v)


def _day(value: Any) -> bool:
    return bool(date.fromisoformat(value).isoformat() == value)


def _shallow(value: Any, levels: int = MAX_JSON_DEPTH) -> bool:
    if not isinstance(value, dict | list):
        return True
    inner = value.values() if isinstance(value, dict) else value
    return levels > 0 and all(_shallow(v, levels - 1) for v in inner)


def _json(value: Any) -> Any:
    """Parsed, if SQLite's own JSON functions can read it too: they know no nan or inf, and stop at a
    nesting depth that differs between versions."""

    def refuse(name: str) -> None:
        raise ValueError(name)

    parsed = json.loads(value, parse_constant=refuse)
    if not _shallow(parsed):
        raise ValueError(f"nested more than {MAX_JSON_DEPTH} levels deep")
    return parsed


def _config(value: Any) -> bool:
    config = _json(value)
    return isinstance(config, dict) and isinstance(config.get("run", {}), dict)


def _params(value: Any) -> bool:
    return isinstance(_json(value), dict)


_amount = _or_none(_number(-1e12, 1e12))


def _metrics(value: Any) -> bool:
    """What readers compute with or sort by: a plain number, or one per cost multiple."""
    metrics = _json(value)
    return isinstance(metrics, dict) and all(
        all(map(_amount, m.values())) if isinstance(m, dict) else _amount(m)
        for m in (metrics.get(k) for k in HEADLINE)
    )


def _model_metrics(value: Any) -> bool:
    return _metrics(value) and isinstance(_json(value).get("sharpe", {}), dict)


def _checks(value: Any) -> bool:
    checks = _json(value)
    return isinstance(checks, list) and all(
        isinstance(c, dict) and isinstance(c.get("name"), str) and c.get("passed") in (True, False, None)
        for c in checks
    )


HEADLINE = (
    "total_return", "cagr", "sharpe", "max_drawdown", "trades", "benchmark_sharpe", "spy_sharpe",
    "benchmark_total_return", "deflated_sharpe", "deflated", "ic_mean", "ic_tstat",
)  # fmt: skip
CHECKS: dict[str, dict[str, Check]] = {  # every other column: text of a normal length
    "trials": {
        "kind": lambda v: v in TRIAL_KINDS, "params_json": _params, "start": _day, "end": _day,
        "sharpe": _or_none(_number(-1000, 1000)), "daily_sharpe": _or_none(_number(-100, 100)),
        "total_return": _amount, "sessions": _number(0, 100_000), "counted": lambda v: v in (0, 1),
    },
    "runs": {
        "run_id": _name, "kind": lambda v: v in RUN_KINDS, "start": _day, "end": _day,
        "config_json": _config, "metrics_json": _metrics, "checks_json": _checks,
        "seed": _number(-(2**63), 2**63), "holdout": lambda v: v == 0,  # the agent has no holdout
    },
    "model_versions": {
        "version": _name, "train_start": _day, "train_end": _day,
        "params_json": _params, "metrics_json": _model_metrics,
    },
    "agent_runs": {
        "mode": lambda v: v in ("weekly", "triage"), "cost_usd": _number(-1e6, 1e6),
        "turns": _number(0, 1e6), "duration_s": _number(0, 1e7),
    },
}  # fmt: skip


def stamp_ok(value: Any, now: datetime) -> bool:
    """Written as the registry writes it (UTC, seconds), so that rows sort by it, and not in the future."""
    try:
        at = datetime.fromisoformat(value)
        return at.astimezone(UTC).isoformat(timespec="seconds") == value and at <= now + CLOCK_TOLERANCE
    except (TypeError, ValueError, OverflowError):
        return False


def fault(table: str, row: Row, columns: list[str], now: datetime) -> str | None:
    """The first of the main table's `columns` that the row lacks or fills with something unusable."""
    for column in columns:
        try:
            value = row[column]
            stamp = column.endswith("_at")
            ok = stamp_ok(value, now) if stamp else CHECKS[table].get(column, _text)(value)
        except (KeyError, TypeError, ValueError, RecursionError):
            ok = False
        if not ok:
            return column
    if table == "agent_runs":
        return None
    first, last = ("start", "end") if "end" in row else ("train_start", "train_end")
    return None if row[first] <= row[last] <= now.date().isoformat() else last
