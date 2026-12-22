"""Experiment registry (SPEC §10): SQLite at `experiments/registry.db`.

Tables:
- `runs`: every `wf backtest` / `wf run` / `wf reproduce`, with everything needed to re-create it
  (resolved config, git commit, config hash, data snapshot hash, feature set hash, seed), its
  metrics, robustness checks, a fingerprint of its fills and equity, and where its artifacts are.
- `trials`: every backtest whose result someone could select from: main runs, sweep points and
  walk-forward windows (`counted = 1`). Diagnostic reruns (2x costs, delay test) are logged with
  `counted = 0`: they don't widen the search. The counted total is the deflated Sharpe's N.
- `holdout_queries`, `model_versions`, `promotions`: written from milestones 5 and 6 on.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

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
"""

RUN_KINDS = ("backtest", "walk_forward", "reproduce")
TRIAL_KINDS = ("backtest", "sweep", "walk_forward_train", "walk_forward_test", "diagnostic")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def at_1x(value: Any) -> Any:
    """A metric as a number: model runs (milestone 5) store some metrics per cost multiple
    (`{"1.0": ..., "1.5": ..., "2.0": ...}`); the leaderboard compares them at 1x costs."""
    if isinstance(value, dict):
        return value.get("1.0", value.get(1.0))
    return value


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


def new_run_id(content_hash: str, when: datetime | None = None) -> str:
    """`YYYYmmdd-HHMMSS-<8 hex>`: sortable by time, unique by content."""
    t = when or datetime.now(UTC)
    return f"{t:%Y%m%d-%H%M%S}-{content_hash[:8]}"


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
        out = []
        for r in rows:
            m = json.loads(r["metrics_json"])
            checks = json.loads(r["checks_json"])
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
                    "spy_sharpe": m.get("benchmark_sharpe", m.get("spy_sharpe")),  # model runs: spy_sharpe
                    "spy_return": m.get("benchmark_total_return"),
                    "deflated_sharpe": m.get("deflated_sharpe", m.get("deflated")),  # model runs: deflated
                    "checks_passed": sum(1 for c in checks if c.get("passed") is True),
                    "checks_failed": sum(1 for c in checks if c.get("passed") is False),
                    "report_path": r["report_path"],
                }
            )
        return pd.DataFrame(out)

    def leaderboard(self) -> pd.DataFrame:
        """Latest research run (backtest or walk-forward) per config name and kind, best Sharpe first."""
        runs = self.runs()
        if runs.empty:
            return runs
        runs = runs[runs["kind"].isin(["backtest", "walk_forward"]) & ~runs["holdout"]]
        latest = runs.drop_duplicates(["name", "kind"], keep="first")
        return latest.sort_values("sharpe", ascending=False, na_position="last").reset_index(drop=True)

    def export_csv(self, path: Path) -> Path:
        """`runs.csv` for spreadsheets."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.runs().to_csv(path, index=False)
        return path

    # ---------------------------------------------------------------- trials
    def record_trial(self, trial: TrialRecord) -> int:
        if trial.kind not in TRIAL_KINDS:
            raise ValueError(f"unknown trial kind {trial.kind!r}")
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
        self, candidate: str, run_id: str, passed: bool, summary: dict[str, Any], at: datetime | None = None
    ) -> None:
        """Log one holdout evaluation (the evaluator's budget is counted from this table)."""
        when = at.astimezone(UTC).isoformat(timespec="seconds") if at is not None else _now()
        with self._connect() as con:
            con.execute(
                "INSERT INTO holdout_queries (created_at, candidate, run_id, passed, summary_json) "
                "VALUES (?, ?, ?, ?, ?)",
                (when, candidate, run_id, int(passed), json.dumps(summary, sort_keys=True, default=str)),
            )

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
