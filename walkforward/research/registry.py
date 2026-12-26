"""Experiment registry (SPEC §10): SQLite at `experiments/registry.db`.

Tables:
- `runs`: every `wf backtest` / `wf run` / `wf reproduce`, with everything needed to re-create it
  (resolved config, git commit, config hash, data snapshot hash, feature set hash, seed), its
  metrics, robustness checks, a fingerprint of its fills and equity, and where its artifacts are.
- `trials`: every backtest whose result someone could select from: main runs, sweep points and
  walk-forward windows (`counted = 1`). Diagnostic reruns (2x costs, delay test) are logged with
  `counted = 0`: they don't widen the search. The counted total is the deflated Sharpe's N.
- `holdout_queries`, `model_versions`, `promotions`: written from milestones 5 and 6 on.
- `studies`: each study's one main test, registered and paid for before it runs (SPEC §7.2), and
  `study_results`: its one result, stored together with its run. Rows can't be changed or deleted. Runs
  without a registration are exploration: counted as trials, never a research pass.
- `challenger_clocks`: when each challenger's forward year started, and its one look (SPEC §8.3).
"""

from __future__ import annotations

import json
import multiprocessing
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pydantic import Field, model_validator

from walkforward.config import CostConfig, StrictModel, StudyBudgetConfig, stored_low_costs, system_costs
from walkforward.data.calendar import MarketCalendar
from walkforward.research.deflated_sharpe import (
    GainTest,
    gain_test,
    largest_autocorrelation,
    without_exposure,
    without_rounding,
)

NOT_ALLOWED = "NOT ALLOWED"  # start of `low_costs` for a run that paid less than the cost rules allow

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    strategy TEXT NOT NULL,
    author TEXT NOT NULL,
    config_json TEXT NOT NULL,
    config_hash TEXT NOT NULL,
    git_commit TEXT NOT NULL,
    data_hash TEXT NOT NULL,
    feature_hash TEXT NOT NULL,
    seed INTEGER NOT NULL,
    start TEXT NOT NULL,
    end TEXT NOT NULL,
    holdout INTEGER NOT NULL DEFAULT 0,
    metrics_json TEXT NOT NULL DEFAULT '{}',
    checks_json TEXT NOT NULL DEFAULT '[]',
    fingerprint TEXT NOT NULL DEFAULT '',
    report_path TEXT NOT NULL DEFAULT '',
    artifacts_path TEXT NOT NULL DEFAULT '',
    parent_run_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS trials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    strategy TEXT NOT NULL,
    author TEXT NOT NULL,
    params_json TEXT NOT NULL,
    start TEXT NOT NULL,
    end TEXT NOT NULL,
    sharpe REAL,
    daily_sharpe REAL,
    total_return REAL,
    sessions INTEGER NOT NULL,
    counted INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS holdout_queries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    candidate TEXT NOT NULL,
    run_id TEXT NOT NULL,
    passed INTEGER,
    summary_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS model_versions (
    version TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    model TEXT NOT NULL,
    feature_set_hash TEXT NOT NULL,
    train_start TEXT NOT NULL,
    train_end TEXT NOT NULL,
    data_hash TEXT NOT NULL,
    git_commit TEXT NOT NULL,
    params_json TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    path TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    mode TEXT NOT NULL,
    model TEXT NOT NULL,
    cost_usd REAL NOT NULL DEFAULT 0,
    turns INTEGER NOT NULL DEFAULT 0,
    duration_s REAL NOT NULL DEFAULT 0,
    outcome TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS promotions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    action TEXT NOT NULL,
    run_id TEXT NOT NULL,
    previous_run_id TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS studies (
    study TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    author TEXT NOT NULL,
    git_commit TEXT NOT NULL,
    main_test TEXT NOT NULL UNIQUE,
    benchmark TEXT NOT NULL,
    points INTEGER NOT NULL,
    alpha REAL NOT NULL,
    config_hash TEXT NOT NULL DEFAULT '',
    declaration_json TEXT NOT NULL,
    rules_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS study_results (
    study TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    run_id TEXT NOT NULL,
    t REAL NOT NULL,
    p_value REAL NOT NULL,
    sessions INTEGER NOT NULL,
    events INTEGER NOT NULL,
    verdict TEXT NOT NULL,
    reasons_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS challenger_clocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    clock_key TEXT NOT NULL,
    run_id TEXT NOT NULL,
    since TEXT NOT NULL,
    created_at TEXT NOT NULL,
    judged_at TEXT NOT NULL DEFAULT '',
    look_session TEXT NOT NULL DEFAULT '',
    passed INTEGER,
    reason TEXT NOT NULL DEFAULT ''
);
""" + "".join(
    # A changed trigger needs a new name (IF NOT EXISTS keeps the old one), and the agent's own registry must
    # be deleted right after a merge: the merge refuses a file whose triggers differ from these.
    f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()} BEFORE {action} ON {table} {when}"
    f"BEGIN SELECT RAISE(ABORT, '{table}: a record can''t be changed or deleted'); END;\n"
    for table, action, when in (
        ("studies", "UPDATE", ""),
        ("studies", "DELETE", ""),
        ("study_results", "UPDATE", ""),
        ("study_results", "DELETE", ""),
        # INSERT OR REPLACE deletes the old row without asking the triggers above
        (
            "studies",
            "INSERT",
            "WHEN EXISTS (SELECT 1 FROM studies WHERE study = NEW.study OR main_test = NEW.main_test) ",
        ),
        ("study_results", "INSERT", "WHEN EXISTS (SELECT 1 FROM study_results WHERE study = NEW.study) "),
        ("challenger_clocks", "UPDATE", "WHEN OLD.judged_at != '' "),
        ("challenger_clocks", "DELETE", ""),
    )
)

RESEARCH_PASS, LEAD, UNDECIDED = "research pass", "lead", "undecided"
OLD_CHECK = "deflated_sharpe"  # a pass/fail check until 2026-12-22; stored in older runs, no longer tallied
CALENDAR = MarketCalendar()  # a main test has one return for each of its sessions
# A main test's three tests: the worst p-value counts; the run's metrics keep all three
TESTS = ("gain", "gain_without_exposure", "gain_over_holding")
CASH = "cash"  # the benchmark of a main test against T-bill returns, whose own Sharpe ratio says nothing

LOOK_COUNT = "SELECT (SELECT COUNT(*) FROM holdout_queries) + (SELECT COUNT(*) FROM runs WHERE holdout = 1)"
RUN_KINDS = ("backtest", "walk_forward", "reproduce")
TRIAL_KINDS = ("backtest", "sweep", "walk_forward_train", "walk_forward_test", "diagnostic")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _max_hold(config: Any) -> int:
    """The holding limit of a stored strategy run in sessions; 0 for models and study scripts."""
    run, portfolio = config.get("run"), config.get("portfolio")
    if not isinstance(run, dict) or not isinstance(portfolio, dict):
        return 0
    return int((run.get("long_hold") or portfolio).get("max_holding_days") or 0)


def at_1x(value: Any) -> Any:
    """A metric as a number: model runs (milestone 5) store some metrics per cost multiple
    (`{"1.0": ..., "1.5": ..., "2.0": ...}`); the leaderboard compares them at 1x costs."""
    if isinstance(value, dict):
        return value.get("1.0", value.get(1.0))
    return value


def _low_costs(config_json: str, base: CostConfig) -> str:
    """What a stored run paid less than the cost rules, for lists; empty for all others."""
    low = stored_low_costs(json.loads(config_json), base)
    if not low.what:
        return ""
    return f"{'approved' if low.approved else NOT_ALLOWED}: {low.what}"


def _dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str, allow_nan=False)


@dataclass
class RunRecord:
    """One row of `runs`."""

    run_id: str
    kind: str
    name: str
    strategy: str
    author: str
    config: dict[str, Any]
    config_hash: str
    git_commit: str
    data_hash: str
    feature_hash: str
    seed: int
    start: str
    end: str
    holdout: bool = False
    metrics: dict[str, Any] = field(default_factory=dict)
    checks: list[dict[str, Any]] = field(default_factory=list)
    fingerprint: str = ""
    report_path: str = ""
    artifacts_path: str = ""
    parent_run_id: str = ""
    created_at: str = field(default_factory=_now)


@dataclass
class TrialRecord:
    """One row of `trials`."""

    run_id: str
    kind: str
    name: str
    strategy: str
    author: str
    params: Mapping[str, Any]
    start: str
    end: str
    sharpe: float | None
    daily_sharpe: float | None
    total_return: float | None
    sessions: int
    counted: bool = True
    created_at: str = field(default_factory=_now)


@dataclass
class ModelVersionRecord:
    """One row of `model_versions` (§6.6): everything needed to reload and audit a trained model."""

    version: str
    model: str
    feature_set_hash: str
    train_start: str
    train_end: str
    data_hash: str
    git_commit: str
    params: Mapping[str, Any]
    metrics: Mapping[str, Any]
    path: str
    created_at: str = field(default_factory=_now)


class MainTest(StrictModel):
    """A study's one main test, as declared in its journal entry (the `main_test` block) before it runs.

    Its returns must be marked to market every day: a trade held for k days books each day's change, never
    its k-day return on every day (or on one)."""

    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")  # the run's name; new to the registry
    rule: str = Field(min_length=1)  # what is traded, in one line
    test: str = Field(min_length=1)  # what the one-sided p-value is about: which gain, over which days
    benchmark: str = Field(min_length=1)  # SPY, or `cash` for a strategy without market exposure
    # Required with `cash`: the premium its trades naturally earn (bonds, sold volatility, ...), or why none.
    # The code removes exposure to SPY and TLT and what always holding the same would have earned
    risk_premium: str | None = Field(default=None, min_length=1)
    points: int
    start: date  # first and last day of the sample; for walk-forward parameters the test windows only
    end: date
    bars: tuple[str, ...] = Field(min_length=1)  # checks that must hold as well, by name
    data_seen: str = Field(min_length=1)  # what related work has already looked at
    capped_gain: bool  # true: a trade can lose far more than it can gain (short options or volatility, carry)
    # Then required: the largest plausible loss (not the largest seen) with everything open at once, as a
    # share of the account
    largest_loss: float | None = Field(default=None, gt=0, le=1)
    config: Path | None = None  # a strategy config: the test is then `wf backtest --study`, and only such
    # a study can lead to a promotion

    @model_validator(mode="after")
    def _consistent(self) -> MainTest:
        if self.end <= self.start:
            raise ValueError("the sample must end after it starts")
        if len(set(self.bars)) < len(self.bars) or OLD_CHECK in self.bars:
            raise ValueError(f"bars must be different checks, without {OLD_CHECK}")
        if self.capped_gain != (self.largest_loss is not None):
            raise ValueError("largest_loss: needed with capped_gain: true, and only then")
        if self.benchmark != CASH and self.benchmark.strip().lower() == CASH:
            raise ValueError(f"write the benchmark as `{CASH}`")
        if (self.benchmark == CASH) != (self.risk_premium is not None):
            raise ValueError(f"risk_premium: needed with benchmark: {CASH}, and only then")
        return self


@dataclass(frozen=True)
class StudyResult:
    """The verdict on a main test: a research pass needs its p-value within `alpha` and every bar."""

    study: str
    run_id: str
    t: float
    p_value: float
    alpha: float
    sessions: int
    events: int
    verdict: str
    reasons: tuple[str, ...] = ()
    decided_by: str = ""  # the test with the worst p-value, one of `TESTS`

    def line(self) -> str:
        text = (
            f"main test {self.study}: {self.verdict.upper()} (t {self.t:.2f}, "
            f"one-sided p {self.p_value:.5f} from {self.decided_by}, paid for {self.alpha:.4f}; "
            f"{self.sessions} sessions, {self.events} events)"
        )
        return text + (f": {'; '.join(self.reasons)}" if self.reasons else "")


@dataclass(frozen=True)
class Clock:
    """A challenger's forward year: it counts the sessions after `since`; judged once."""

    name: str
    key: str
    since: str
    judged_at: str = ""
    look_session: str = ""
    passed: bool = False
    reason: str = ""


def _clock(r: Any) -> Clock:
    return Clock(
        r["name"],
        r["clock_key"],
        r["since"],
        r["judged_at"],
        r["look_session"],
        bool(r["passed"]),
        r["reason"],
    )


def clock_config(key: str) -> str:
    """The strategy config's hash: a clock key's first part, before the feed, start and research run."""
    return key.split("|", maxsplit=1)[0]


def _sharpe(returns: np.ndarray) -> float:
    """Mean over standard deviation, per day; without any variation, infinite in the mean's direction."""
    mean, sd = float(returns.mean()), float(returns.std())
    return mean / sd if sd > 0 else float(np.sign(mean)) * np.inf if mean else 0.0


def _registered(row: sqlite3.Row) -> tuple[MainTest, StudyBudgetConfig]:
    """A registration's declaration and the rules in force then."""
    known = StudyBudgetConfig.model_fields
    rules = {k: v for k, v in json.loads(row["rules_json"]).items() if k in known}
    return MainTest.model_validate_json(row["declaration_json"]), StudyBudgetConfig.model_validate(rules)


def _daily_returns(
    main: MainTest, rules: StudyBudgetConfig, returns: pd.Series, benchmark: pd.Series,
    market: pd.Series | None, bonds: pd.Series | None, held: pd.Series | None, flat_overnight: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:  # fmt: skip
    """The daily returns of the strategy, the benchmark, SPY, TLT and always holding the same; refused
    unless they cover the declared sample, session by session. The messages say nothing about the result."""
    if not returns.index.equals(benchmark.index):
        raise ValueError("returns and benchmark must share their sessions")
    if returns.empty:
        raise ValueError("no sessions to test")
    days = [date.fromisoformat(str(d)[:10]) for d in returns.index]
    if any(a >= b for a, b in pairwise(days)):
        raise ValueError("one return a session, in order")
    late, early = (days[0] - main.start).days, (main.end - days[-1]).days
    if not (0 <= late <= rules.edge_days and 0 <= early <= rules.edge_days):
        raise ValueError(f"the sample {days[0]}..{days[-1]} isn't the declared {main.start}..{main.end}")
    sessions = set(CALENDAR.sessions(days[0], days[-1]))
    if off := sorted(sessions.symmetric_difference(days)):
        raise ValueError(
            f"{len(off)} sessions missing or not in the exchange calendar, the first {off[0]}: every session "
            "needs its return, 0 without a position"
        )
    if main.benchmark == rules.market:
        market = benchmark
    arrays = [returns.to_numpy(dtype=float), benchmark.to_numpy(dtype=float)]
    for symbol, series in ((rules.market, market), (rules.bonds, bonds)):
        if series is None or not series.index.equals(returns.index):
            raise ValueError(f"needs {symbol}'s daily returns on the same sessions as well")
        arrays.append(series.to_numpy(dtype=float))
        if np.ptp(arrays[-1]) == 0:
            raise ValueError(f"{symbol}'s returns never change: not the real ones")
    if held is None or not held.index.equals(returns.index):
        raise ValueError("needs the daily returns of always holding the same positions, on the same sessions")
    own, base, spy, tlt = arrays
    same = held.to_numpy(dtype=float)
    arrays.append(same)
    if not np.isfinite(arrays).all():
        raise ValueError("the daily returns have missing values")
    if main.benchmark == CASH and not base.any():
        raise ValueError("cash that never earns anything: the benchmark needs the T-bill returns")
    _check_held(same, base if main.benchmark == CASH else np.zeros(len(same)), flat_overnight)
    return own, base, spy, tlt, same


def _check_held(same: np.ndarray, idle: np.ndarray, flat_overnight: bool) -> None:
    """`idle`: what the account earns without any position. Always holding the same earns just that if nothing
    was ever held at a close; a study script must say so, or it forgot to compute it."""
    nothing = np.allclose(same, idle, rtol=0, atol=1e-12)
    if nothing and not flat_overnight:
        raise ValueError(
            "always holding the same earned nothing: say `flat_overnight` if nothing was ever held at a close"
        )
    if flat_overnight and not nothing:
        raise ValueError("`flat_overnight`, but always holding the same isn't what idle cash earned")
    if not same.any() and idle.any():
        raise ValueError("against cash, always holding the same earns at least the bills")


def _judge_gain(
    main: MainTest, rules: StudyBudgetConfig, returns: pd.Series, benchmark: pd.Series,
    market: pd.Series | None, bonds: pd.Series | None, held: pd.Series | None, flat_overnight: bool,
    events: int,
) -> tuple[dict[str, GainTest], list[str]]:  # fmt: skip
    """The three tests (`TESTS`; the worst one counts): the gain, the gain without its stock and bond
    exposure, and the gain over always holding the same positions at their average size.

    And what else rules out a pass: a Sharpe ratio not above the benchmark's, returns booked over several
    days, a loss above the declared."""
    own, base, spy, tlt, same = _daily_returns(
        main, rules, returns, benchmark, market, bonds, held, flat_overnight
    )
    gain, declared = without_rounding(own - base, own), main.largest_loss
    if main.benchmark == CASH:
        spy, tlt = spy - base, tlt - base  # what holding them earned beyond cash
    losses = [declared] * rules.rare_loss_sessions if declared else []
    tests = [
        gain_test(
            g, events, lags=rules.lags, full_events=rules.full_events, error_factor=rules.error_factor,
            losses=losses,
        )
        for g in (
            gain, without_exposure(gain, spy, tlt), without_rounding(own - same, own, rules.min_active_share)
        )
    ]  # fmt: skip
    doubts = []
    if main.benchmark != CASH and _sharpe(own) <= _sharpe(base):
        doubts.append(f"Sharpe not above {main.benchmark}'s")
    # Against cash the gain alone: the interest on idle cash is nearly the same every day
    booked = max(
        largest_autocorrelation(x, rules.lags) for x in ([gain] if main.benchmark == CASH else (own, gain))
    )
    if booked > rules.max_autocorrelation:
        doubts.append(f"not marked to market daily (autocorrelation {booked:.2f})")
    if declared and -own.min() > declared:
        doubts.append(f"lost {-own.min():.2%} in a day, declared {declared:.2%}")
    return dict(zip(TESTS, tests, strict=True)), doubts


def new_run_id(content_hash: str, when: datetime | None = None) -> str:
    """`YYYYmmdd-HHMMSS-<8 hex>`: sortable by time, unique by content."""
    t = when or datetime.now(UTC)
    return f"{t:%Y%m%d-%H%M%S}-{content_hash[:8]}"


def importing_the_script() -> bool:
    """Is this a new process that still imports its parent's script, so runs it again if it has no `__main__`
    guard? (`parent_process()` says None until that is over.)"""
    return bool(getattr(multiprocessing.current_process(), "_inheriting", False))


def _refuse_in_a_worker() -> None:
    if importing_the_script():
        raise RuntimeError(
            "a worker process never writes to the registry: put the script's work under "
            'if __name__ == "__main__":'
        )


class Registry:
    """The experiment registry database."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    # ---------------------------------------------------------------- runs
    def record_run(self, run: RunRecord) -> None:
        if run.kind not in RUN_KINDS:
            raise ValueError(f"unknown run kind {run.kind!r}")
        with self._connect() as con:
            self._insert_run(con, run)

    @staticmethod
    def _insert_run(con: sqlite3.Connection, run: RunRecord) -> None:
        _refuse_in_a_worker()
        con.execute(
            """INSERT INTO runs (run_id, created_at, kind, name, strategy, author, config_json,
            config_hash, git_commit, data_hash, feature_hash, seed, start, end, holdout,
            metrics_json, checks_json, fingerprint, report_path, artifacts_path, parent_run_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run.run_id,
                run.created_at,
                run.kind,
                run.name,
                run.strategy,
                run.author,
                _dumps(run.config),
                run.config_hash,
                run.git_commit,
                run.data_hash,
                run.feature_hash,
                run.seed,
                run.start,
                run.end,
                int(run.holdout),
                _dumps(run.metrics),
                _dumps(run.checks),
                run.fingerprint,
                run.report_path,
                run.artifacts_path,
                run.parent_run_id,
            ),
        )

    @staticmethod
    def _run_from_row(row: sqlite3.Row) -> RunRecord:
        return RunRecord(
            run_id=row["run_id"],
            kind=row["kind"],
            name=row["name"],
            strategy=row["strategy"],
            author=row["author"],
            config=json.loads(row["config_json"]),
            config_hash=row["config_hash"],
            git_commit=row["git_commit"],
            data_hash=row["data_hash"],
            feature_hash=row["feature_hash"],
            seed=row["seed"],
            start=row["start"],
            end=row["end"],
            holdout=bool(row["holdout"]),
            metrics=json.loads(row["metrics_json"]),
            checks=json.loads(row["checks_json"]),
            fingerprint=row["fingerprint"],
            report_path=row["report_path"],
            artifacts_path=row["artifacts_path"],
            parent_run_id=row["parent_run_id"],
            created_at=row["created_at"],
        )

    def get_run(self, run_id: str) -> RunRecord:
        """A run by its full ID or a unique prefix."""
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM runs WHERE run_id = ? OR run_id LIKE ? ORDER BY run_id", (run_id, f"{run_id}%")
            ).fetchall()
        exact = [r for r in rows if r["run_id"] == run_id]
        if exact:
            return self._run_from_row(exact[0])
        if not rows:
            raise KeyError(f"no run {run_id!r}")
        if len(rows) > 1:
            raise KeyError(f"run id prefix {run_id!r} is ambiguous ({len(rows)} runs)")
        return self._run_from_row(rows[0])

    def runs(self) -> pd.DataFrame:
        """All runs, newest first, with their headline metrics as columns."""
        with self._connect() as con:
            rows = con.execute("SELECT * FROM runs ORDER BY created_at DESC, run_id DESC").fetchall()
        out, base = [], system_costs()  # read once, not for every run
        for r in rows:
            m = json.loads(r["metrics_json"])
            checks = [c for c in json.loads(r["checks_json"]) if c.get("name") != OLD_CHECK]
            out.append(
                {
                    "run_id": r["run_id"],
                    "created_at": r["created_at"],
                    "kind": r["kind"],
                    "name": r["name"],
                    "strategy": r["strategy"],
                    "author": r["author"],
                    "start": r["start"],
                    "end": r["end"],
                    "holdout": bool(r["holdout"]),
                    "git_commit": r["git_commit"],
                    "config_hash": r["config_hash"],
                    "data_hash": r["data_hash"],
                    "total_return": at_1x(m.get("total_return")),
                    "cagr": m.get("cagr"),
                    "sharpe": at_1x(m.get("sharpe")),
                    "max_drawdown": m.get("max_drawdown"),
                    "trades": m.get("trades"),
                    "max_hold": _max_hold(json.loads(r["config_json"])),
                    "spy_sharpe": m.get("benchmark_sharpe", m.get("spy_sharpe")),  # model runs: spy_sharpe
                    "spy_return": m.get("benchmark_total_return"),
                    "deflated_sharpe": m.get("deflated_sharpe", m.get("deflated")),  # model runs: deflated
                    "checks_passed": sum(1 for c in checks if c.get("passed") is True),
                    "checks_failed": sum(1 for c in checks if c.get("passed") is False),
                    "report_path": r["report_path"],
                    "low_costs": _low_costs(r["config_json"], base),
                }
            )
        return pd.DataFrame(out)

    def runs_on_holdout(self) -> list[tuple[str, str]]:
        """ID and time of every run that was allowed to reach into the holdout, oldest first."""
        with self._connect() as con:
            rows = con.execute(
                "SELECT run_id, created_at FROM runs WHERE holdout = 1 ORDER BY created_at, run_id"
            )
            return [(r["run_id"], r["created_at"]) for r in rows]

    def leaderboard(self) -> pd.DataFrame:
        """Latest research run (backtest or walk-forward) per config name and kind, best Sharpe first.
        Runs that paid less than the cost rules allow come last."""
        runs = self.runs()
        if runs.empty:
            return runs
        runs = runs[runs["kind"].isin(["backtest", "walk_forward"]) & ~runs["holdout"]]
        latest = runs.drop_duplicates(["name", "kind"], keep="first")
        latest = latest.sort_values("sharpe", ascending=False, na_position="last")
        refused = latest["low_costs"].str.startswith(NOT_ALLOWED)
        return pd.concat([latest[~refused], latest[refused]], ignore_index=True)

    def export_csv(self, path: Path) -> Path:
        """`runs.csv` for spreadsheets."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.runs().to_csv(path, index=False)
        return path

    # ---------------------------------------------------------------- trials
    def record_trial(self, trial: TrialRecord) -> int:
        if trial.kind not in TRIAL_KINDS:
            raise ValueError(f"unknown trial kind {trial.kind!r}")
        _refuse_in_a_worker()
        with self._connect() as con:
            cur = con.execute(
                """INSERT INTO trials (run_id, created_at, kind, name, strategy, author, params_json,
                start, end, sharpe, daily_sharpe, total_return, sessions, counted)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    trial.run_id,
                    trial.created_at,
                    trial.kind,
                    trial.name,
                    trial.strategy,
                    trial.author,
                    _dumps(dict(trial.params)),
                    trial.start,
                    trial.end,
                    trial.sharpe,
                    trial.daily_sharpe,
                    trial.total_return,
                    trial.sessions,
                    int(trial.counted),
                ),
            )
            return int(cur.lastrowid or 0)

    def trials(self, run_id: str | None = None) -> pd.DataFrame:
        query, args = "SELECT * FROM trials", tuple[str, ...]()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with self._connect() as con:
            return pd.read_sql_query(query + " ORDER BY id", con, params=args)

    def trial_count(self) -> int:
        """The global number of counted trials (the deflated Sharpe's N)."""
        with self._connect() as con:
            return int(con.execute("SELECT COUNT(*) FROM trials WHERE counted = 1").fetchone()[0])

    def trial_sharpe_variance(self) -> float:
        """Variance of the counted trials' daily Sharpe ratios (0 with fewer than two)."""
        with self._connect() as con:
            values = [
                float(r[0])
                for r in con.execute(
                    "SELECT daily_sharpe FROM trials WHERE counted = 1 AND daily_sharpe IS NOT NULL"
                )
            ]
        if len(values) < 2:
            return 0.0
        return float(pd.Series(values).var(ddof=1))

    # ---------------------------------------------------------------- studies and their main tests (§7.2)
    def register_study(
        self, study: str, main: MainTest, rules: StudyBudgetConfig, *, commit: str, author: str = "human",
        config_hash: str = "", at: datetime | None = None,
    ) -> int:  # fmt: skip
        """Register and pay for a study's main test; returns the points left this year. Refused if the
        study or its main test exists or has been run, or if the year's budget can't pay."""
        when = (at or datetime.now(UTC)).astimezone(UTC)
        settings = rules.model_dump(mode="json")
        if when.date() < rules.start:
            raise ValueError(f"main tests start on {rules.start}; until then every run is exploration")
        if not commit:
            raise ValueError("a main test needs the commit that holds its declaration")
        if main.points not in rules.prices:
            raise ValueError(f"a main test costs one of {list(rules.prices)} points, not {main.points}")
        missing = [b for b in rules.required_bars if b not in main.bars]
        if missing:
            raise ValueError(f"the bars must include {missing}")
        if main.start < rules.bonds_start:
            raise ValueError(
                f"a main test can't start before {rules.bonds_start}: {rules.bonds} has no returns by then"
            )
        CALENDAR.sessions(main.start, main.end)  # refused outside the calendar: it could never be checked
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")  # two registrations at once can't both spend the last points
            if con.execute("SELECT 1 FROM studies WHERE study = ?", (study,)).fetchone():
                raise ValueError(f"{study} has its main test already: one a study")
            if con.execute("SELECT 1 FROM studies WHERE main_test = ?", (main.name,)).fetchone():
                raise ValueError(f"{main.name} is another study's main test")
            ran = con.execute(
                "SELECT run_id FROM runs WHERE name = :name "
                "OR json_extract(config_json, '$.journal') = :study "
                "UNION SELECT run_id FROM trials WHERE name = :name LIMIT 1",
                {"name": main.name, "study": study},
            ).fetchone()
            if ran:
                raise ValueError(
                    f"{main.name} or its study has already run ({ran[0]}): register before running"
                )
            paid = con.execute(
                "SELECT points, rules_json FROM studies WHERE substr(created_at, 1, 4) = ? "
                "ORDER BY created_at",
                (f"{when.year:04d}",),
            ).fetchall()
            if paid:
                first = json.loads(paid[0]["rules_json"])
                changed = [k for k, v in settings.items() if k in first and first[k] != v]
                if changed:
                    raise ValueError(f"study_budget {changed} changed during {when.year}: only on 1 January")
            left = rules.points_per_year - sum(int(p["points"]) for p in paid)
            if main.points > left:
                raise ValueError(f"{main.points} points needed, {left} left in {when.year}")
            con.execute(
                "INSERT INTO studies VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    study, when.isoformat(timespec="seconds"), author, commit, main.name, main.benchmark,
                    main.points, main.points * rules.point_probability, config_hash,
                    _dumps(main.model_dump(mode="json")), _dumps(settings),
                ),
            )  # fmt: skip
        return left - main.points

    def check_run(
        self, name: str, study: str = "", *, benchmark_name: str | None = None, config_hash: str = ""
    ) -> None:
        """Before a run: is it this study's main test, not run yet? Without a study: is `name` free, so
        that nobody looks at a registered test's result without recording it?"""
        with self._connect() as con:
            self._check_run(con, name, study, benchmark_name, config_hash)

    @staticmethod
    def _check_run(
        con: sqlite3.Connection, name: str, study: str, benchmark: str | None, config_hash: str
    ) -> sqlite3.Row | None:
        if not study:
            waiting = con.execute(
                "SELECT study FROM studies WHERE main_test = ? "
                "AND study NOT IN (SELECT study FROM study_results)",
                (name,),
            ).fetchone()
            if waiting:
                raise ValueError(f"{name} is the main test of {waiting[0]}: run it as that study")
            return None
        row: sqlite3.Row | None = con.execute("SELECT * FROM studies WHERE study = ?", (study,)).fetchone()
        if row is None:
            raise ValueError(
                f"{study} has no registered main test: `wf study register {study}` before it runs"
            )
        if con.execute("SELECT 1 FROM study_results WHERE study = ?", (study,)).fetchone():
            raise ValueError(f"{study} has its result already: one a study")
        if row["main_test"] != name:
            raise ValueError(f"the main test of {study} is {row['main_test']}, not {name}")
        if benchmark is not None and row["benchmark"] != benchmark:
            raise ValueError(f"{study} is tested against {row['benchmark']}, not {benchmark}")
        if row["config_hash"] != config_hash:
            raise ValueError(
                f"{study}: the strategy config isn't the registered one"
                if config_hash
                else f"{study} registered a strategy config: run it with `wf backtest --study`"
            )
        ran = con.execute("SELECT run_id FROM runs WHERE name = ? LIMIT 1", (name,)).fetchone()
        if ran:
            raise ValueError(
                f"{name} has already run without its study ({ran[0]}): it can't be tested any more"
            )
        return row

    def registration(self, study: str) -> tuple[MainTest, StudyBudgetConfig] | None:
        """The main test that this study registered, if any, and the rules in force then."""
        rows = self._rows("SELECT declaration_json, rules_json FROM studies WHERE study = ?", (study,))
        return _registered(rows[0]) if rows else None

    def check_main_returns(
        self, study: str, returns: pd.Series, benchmark: pd.Series, market: pd.Series | None = None,
        bonds: pd.Series | None = None, held: pd.Series | None = None, flat_overnight: bool = False,
    ) -> None:  # fmt: skip
        """Before the first trial is logged or a result is shown: would `record_main_run` take these daily
        returns? Otherwise a result could be seen without being recorded."""
        registered = self.registration(study)
        if registered is None:
            raise ValueError(f"{study} has no registered main test")
        _daily_returns(*registered, returns, benchmark, market, bonds, held, flat_overnight)

    def record_main_run(
        self, run: RunRecord, study: str, returns: pd.Series, benchmark: pd.Series, events: int,
        *, benchmark_name: str | None = None, config_hash: str = "", market: pd.Series | None = None,
        bonds: pd.Series | None = None, held: pd.Series | None = None, flat_overnight: bool = False,
    ) -> StudyResult:  # fmt: skip
        """Log the run of a study's main test together with its verdict. The p-value is computed here, from
        the daily returns after 1x costs and the benchmark's on the same sessions, by the rules in force
        when the study was registered (a rule added since then counts with its default value): the worst one
        of the gain, of the gain without its stock and bond exposure, and of the gain over always holding
        the same positions.
        `market`: SPY's daily returns on the same sessions, needed when the benchmark isn't SPY itself.
        `bonds`: TLT's, always needed. `held`: what `holding.always_holding` gives for the strategy's daily
        positions, always needed (with the T-bill returns as its `cash` against `cash`). If it earned nothing
        (or the bills only), `flat_overnight` must say that no position was ever held at a session's close.
        Against `cash`: `benchmark` holds the T-bill returns, and `returns` the interest on idle cash too.

        What the result shows about the returns (booked over several days, a larger loss than declared) is
        recorded as a missed bar, not refused: the study has been looked at."""
        events = int(events)  # numpy's integers would be stored as raw bytes
        if run.kind != "backtest" or run.holdout:
            raise ValueError("a main test is a backtest on research data")
        names = [str(c.get("name")) for c in run.checks]
        if len(set(names)) < len(names):
            raise ValueError("two checks have the same name")
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._check_run(con, run.name, study, benchmark_name, config_hash)
            if row is None:
                raise ValueError("a main run needs its study")
            if datetime.fromisoformat(run.created_at) < datetime.fromisoformat(row["created_at"]):
                raise ValueError(f"the run started before {study} was registered")
            main, rules = _registered(row)
            tests, doubts = _judge_gain(
                main, rules, returns, benchmark, market, bonds, held, flat_overnight, events
            )
            decided_by = max(tests, key=lambda k: tests[k].p_value)
            test = tests[decided_by]
            run.metrics = {
                **run.metrics, "main_test_decided_by": decided_by,
                **{f"main_test_p_{k}": v.p_value for k, v in tests.items()},
            }  # fmt: skip
            found = {str(c.get("name")): c.get("passed") for c in run.checks if c.get("name") != OLD_CHECK}
            bars = [f"{b} not met" for b in main.bars if found.get(b) is not True]
            bars += [f"{c} failed" for c, ok in found.items() if ok is False and c not in main.bars]
            bars += doubts
            if not (low := stored_low_costs(run.config)).allowed:
                bars.append(low.refusal())
            sample = []
            if test.sessions < rules.min_sessions:
                sample.append(f"{test.sessions} of {rules.min_sessions} sessions")
            if test.events < rules.min_events:
                sample.append(f"{test.events} of {rules.min_events} events")
            paid = float(row["alpha"])
            if not test.p_value <= paid:
                sample.append(f"p {test.p_value:.5f} above {paid:.4f}")
            verdict = UNDECIDED if bars else LEAD if sample else RESEARCH_PASS
            self._insert_run(con, run)
            con.execute(
                "INSERT INTO study_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    study, _now(), run.run_id, test.t, test.p_value, test.sessions, test.events, verdict,
                    _dumps(bars + sample),
                ),
            )  # fmt: skip
        return StudyResult(
            study, run.run_id, test.t, test.p_value, paid, test.sessions, test.events, verdict,
            tuple(bars + sample), decided_by,
        )  # fmt: skip

    def _rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        """Rows of the newer tables; none if this file was last opened by older code (read-only users can't
        add the tables)."""
        with self._connect() as con:
            try:
                return con.execute(sql, params).fetchall()
            except sqlite3.OperationalError as exc:
                if "no such table" in str(exc):
                    return []
                raise

    def studies(self) -> pd.DataFrame:
        """Every registered main test with its result (`verdict` "not run yet" before), newest first."""
        columns = [
            "study", "created_at", "main_test", "benchmark", "points", "alpha", "run_id", "t", "p_value",
            "sessions", "events", "verdict", "reasons",
        ]  # fmt: skip
        rows = self._rows(
            "SELECT s.study, s.created_at, s.main_test, s.benchmark, s.points, s.alpha, r.run_id, r.t, "
            "r.p_value, r.sessions, r.events, COALESCE(r.verdict, 'not run yet') AS verdict, "
            "COALESCE(r.reasons_json, '[]') AS reasons "
            "FROM studies s LEFT JOIN study_results r USING (study) ORDER BY s.created_at DESC, s.study"
        )
        df = pd.DataFrame([dict(r) for r in rows], columns=columns)
        return df.assign(reasons=[("; ".join(json.loads(r))) for r in df["reasons"]])

    def points_spent(self, year: int) -> int:
        """Points paid in a calendar year (UTC), whatever came of the studies."""
        rows = self._rows(
            "SELECT COALESCE(SUM(points), 0) FROM studies WHERE substr(created_at, 1, 4) = ?",
            (f"{year:04d}",),
        )
        return int(rows[0][0]) if rows else 0

    def research_pass(self, config_hash: str) -> str | None:
        """The run of the first research pass of exactly this strategy config, if any."""
        rows = self._rows(
            "SELECT r.run_id FROM study_results r JOIN studies s USING (study) WHERE r.verdict = ? "
            "AND s.config_hash = ? AND s.config_hash != '' ORDER BY r.created_at, r.study LIMIT 1",
            (RESEARCH_PASS, config_hash),
        )
        return str(rows[0][0]) if rows else None

    # ---------------------------------------------------------------- challengers' one look (§8.3)
    def clock(self, name: str) -> Clock | None:
        """The challenger's latest clock."""
        rows = self._rows("SELECT * FROM challenger_clocks WHERE name = ? ORDER BY id DESC LIMIT 1", (name,))
        return _clock(rows[0]) if rows else None

    def clock_restarts(self, name: str) -> int:
        """How often the challenger's clock has started anew: each time gives it a fresh year."""
        rows = self._rows("SELECT COUNT(*) FROM challenger_clocks WHERE name = ?", (name,))
        return max(int(rows[0][0]) - 1, 0)

    def judged(self, key: str) -> Clock | None:
        """The one look of the strategy config in `key` (its first part), under any name, feed or start."""
        rows = self._rows("SELECT * FROM challenger_clocks WHERE judged_at != '' ORDER BY id", ())
        return next((c for c in map(_clock, rows) if clock_config(c.key) == clock_config(key)), None)

    def start_clock(self, name: str, key: str, run_id: str, since: date) -> bool:
        """Start counting sessions after `since`; False if this clock (same `key`) is already the latest, or
        if its strategy config had its one look (`judged`)."""
        latest = self.clock(name)
        if (latest is not None and latest.key == key) or self.judged(key) is not None:
            return False
        with self._connect() as con:
            con.execute(
                "INSERT INTO challenger_clocks (name, clock_key, run_id, since, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (name, key, run_id, since.isoformat(), _now()),
            )
        return True

    def record_look(self, name: str, key: str, session: str, passed: bool, reason: str) -> None:
        """The challenger's one look, on its data up to `session`. A second one is refused, also for the
        same strategy config under another name (two clocks can run at once)."""
        if self.judged(key) is not None:
            raise ValueError(f"{name} has no open look: a strategy config is judged once")
        with self._connect() as con:
            done = con.execute(
                "UPDATE challenger_clocks SET judged_at = ?, look_session = ?, passed = ?, reason = ? "
                "WHERE id = (SELECT MAX(id) FROM challenger_clocks WHERE name = ?) "
                "AND clock_key = ? AND judged_at = ''",
                (_now(), session, int(passed), reason, name, key),
            ).rowcount
            if done != 1:
                raise ValueError(f"{name} has no open look: a challenger is judged once")

    # ---------------------------------------------------------------- model versions (§6.6)
    def record_model_version(self, mv: ModelVersionRecord) -> None:
        with self._connect() as con:
            con.execute(
                """INSERT INTO model_versions (version, created_at, model, feature_set_hash, train_start,
                train_end, data_hash, git_commit, params_json, metrics_json, path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    mv.version, mv.created_at, mv.model, mv.feature_set_hash, mv.train_start, mv.train_end,
                    mv.data_hash, mv.git_commit, _dumps(dict(mv.params)), _dumps(dict(mv.metrics)), mv.path,
                ),
            )  # fmt: skip

    def model_version(self, version: str) -> ModelVersionRecord:
        with self._connect() as con:
            row = con.execute("SELECT * FROM model_versions WHERE version = ?", (version,)).fetchone()
        if row is None:
            raise KeyError(f"no model version {version!r}")
        return ModelVersionRecord(
            version=row["version"], model=row["model"], feature_set_hash=row["feature_set_hash"],
            train_start=row["train_start"], train_end=row["train_end"], data_hash=row["data_hash"],
            git_commit=row["git_commit"], params=json.loads(row["params_json"]),
            metrics=json.loads(row["metrics_json"]), path=row["path"], created_at=row["created_at"],
        )  # fmt: skip

    def model_versions(self) -> pd.DataFrame:
        with self._connect() as con:
            return pd.read_sql_query("SELECT * FROM model_versions ORDER BY created_at", con)

    # ---------------------------------------------------------------- holdout queries
    def record_holdout_query(
        self, candidate: str, run_id: str, passed: bool, summary: dict[str, Any], at: datetime | None = None,
        looks_before: int | None = None,
    ) -> bool:  # fmt: skip
        """Log one holdout evaluation (the evaluator's budget is counted from this table). With `looks_before`
        only if `look_count` is still that, compared and written in one step; False: nothing was written."""
        when = at.astimezone(UTC).isoformat(timespec="seconds") if at is not None else _now()
        text = json.dumps(summary, sort_keys=True, default=str)
        with self._connect() as con:
            done = con.execute(
                "INSERT INTO holdout_queries (created_at, candidate, run_id, passed, summary_json) "
                f"SELECT ?, ?, ?, ?, ? WHERE ? IS NULL OR ({LOOK_COUNT}) = ?",
                (when, candidate, run_id, int(passed), text, looks_before, looks_before),
            )
            return done.rowcount == 1

    def look_count(self) -> int:
        """Looks at the holdout so far: evaluations, and runs that were allowed to reach into it."""
        with self._connect() as con:
            return int(con.execute(LOOK_COUNT).fetchone()[0])

    def holdout_queries(self) -> pd.DataFrame:
        with self._connect() as con:
            df = pd.read_sql_query("SELECT * FROM holdout_queries ORDER BY id", con)
        df["passed"] = df["passed"].astype(bool)
        return df

    # ---------------------------------------------------------------- research agent runs (§9.3, §9.5)
    def record_agent_run(
        self, mode: str, model: str, cost_usd: float, turns: int, duration_s: float, outcome: str,
        note: str = "", at: datetime | None = None,
    ) -> None:  # fmt: skip
        """Log one LLM run (or a run the budget gate refused: outcome `skipped`, cost 0)."""
        when = at.astimezone(UTC).isoformat(timespec="seconds") if at is not None else _now()
        with self._connect() as con:
            con.execute(
                "INSERT INTO agent_runs (started_at, mode, model, cost_usd, turns, duration_s, outcome, "
                "note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (when, mode, model, float(cost_usd), int(turns), float(duration_s), outcome, note),
            )

    def agent_runs(self) -> pd.DataFrame:
        with self._connect() as con:
            return pd.read_sql_query("SELECT * FROM agent_runs ORDER BY id", con)

    def agent_spend(self, year: int, month: int) -> float:
        """Logged LLM cost in a calendar month (UTC)."""
        runs = self.agent_runs()
        if runs.empty:
            return 0.0
        at = pd.to_datetime(runs["started_at"], utc=True, format="ISO8601")
        return float(runs.loc[(at.dt.year == year) & (at.dt.month == month), "cost_usd"].sum())

    # ---------------------------------------------------------------- promotions
    def record_promotion(self, action: str, run_id: str, previous_run_id: str = "", reason: str = "") -> None:
        if action not in ("promote", "demote"):
            raise ValueError(f"unknown promotion action {action!r}")
        with self._connect() as con:
            con.execute(
                "INSERT INTO promotions (created_at, action, run_id, previous_run_id, reason) "
                "VALUES (?, ?, ?, ?, ?)",
                (_now(), action, run_id, previous_run_id, reason),
            )

    def champion(self) -> str | None:
        """The current champion's run ID: the latest promotion's run, or after a demotion the
        run it fell back to (None for cash or before any promotion)."""
        with self._connect() as con:
            row = con.execute("SELECT * FROM promotions ORDER BY id DESC LIMIT 1").fetchone()
        if row is None:
            return None
        if row["action"] == "promote":
            return str(row["run_id"])
        return str(row["previous_run_id"]) or None
