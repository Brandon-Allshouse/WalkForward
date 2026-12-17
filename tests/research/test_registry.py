"""Experiment registry: runs, trials, trial counts, leaderboard, promotions."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from walkforward.research.registry import Registry, RunRecord, TrialRecord, at_1x, new_run_id


def run(
    run_id: str, name: str = "a", kind: str = "backtest", sharpe: float | None = 1.0, **kw: object
) -> RunRecord:
    fields: dict[str, object] = {
        "run_id": run_id,
        "kind": kind,
        "name": name,
        "strategy": "rsi2",
        "author": "human",
        "config": {"run": {"name": name}},
        "config_hash": "c" * 64,
        "git_commit": "abc",
        "data_hash": "d" * 64,
        "feature_hash": "none",
        "seed": 1,
        "start": "2020-01-02",
        "end": "2020-12-31",
        "metrics": {"sharpe": sharpe, "total_return": 0.1, "benchmark_sharpe": 0.8},
        "checks": [
            {"name": "x", "passed": True},
            {"name": "y", "passed": False},
            {"name": "z", "passed": None},
        ],
        "created_at": f"2026-12-15T00:00:{run_id[-2:]}+00:00",
    }
    fields.update(kw)
    return RunRecord(**fields)  # type: ignore[arg-type]


def trial(
    run_id: str, daily_sharpe: float | None, counted: bool = True, kind: str = "backtest"
) -> TrialRecord:
    return TrialRecord(
        run_id=run_id,
        kind=kind,
        name="a",
        strategy="rsi2",
        author="agent",
        params={"x": 1},
        start="2020-01-02",
        end="2020-12-31",
        sharpe=None if daily_sharpe is None else daily_sharpe * 15.87,
        daily_sharpe=daily_sharpe,
        total_return=0.1,
        sessions=250,
        counted=counted,
    )


def test_run_round_trip_and_prefix_lookup(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "x" / "registry.db")
    rec = run("20261215-000000-aaaa0001", holdout=True, report_path="r.html")
    reg.record_run(rec)
    reg.record_run(run("20261215-000000-bbbb0002"))
    back = reg.get_run("20261215-000000-aaaa")
    assert back == rec
    with pytest.raises(KeyError, match="ambiguous"):
        reg.get_run("20261215")
    with pytest.raises(KeyError, match="no run"):
        reg.get_run("nope")
    with pytest.raises(ValueError, match="run kind"):
        reg.record_run(run("x", kind="sweep"))
    assert Registry(tmp_path / "x" / "registry.db").get_run(rec.run_id).holdout  # reopen: schema kept


def test_exact_id_wins_over_prefix(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    reg.record_run(run("ab01"))
    reg.record_run(run("ab0101"))
    assert reg.get_run("ab01").run_id == "ab01"


def test_trials_count_and_variance(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    assert reg.trial_count() == 0
    assert reg.trial_sharpe_variance() == 0.0
    reg.record_trial(trial("r1", 0.1))
    assert reg.trial_sharpe_variance() == 0.0  # one trial: no variance yet
    reg.record_trial(trial("r1", 0.3))
    reg.record_trial(trial("r1", 5.0, counted=False, kind="diagnostic"))
    reg.record_trial(trial("r2", None, kind="sweep"))
    assert reg.trial_count() == 3
    assert reg.trial_sharpe_variance() == pytest.approx(0.02)  # var(0.1, 0.3), ddof 1
    assert len(reg.trials("r1")) == 3
    assert len(reg.trials()) == 4
    assert reg.trials("r1")["params_json"].iloc[0] == '{"x": 1}'
    with pytest.raises(ValueError, match="trial kind"):
        reg.record_trial(trial("r1", 0.1, kind="other"))


def test_leaderboard_and_csv(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    assert reg.leaderboard().empty
    reg.record_run(run("20261215-000000-old00001", name="a", sharpe=3.0))
    reg.record_run(run("20261215-000000-new00002", name="a", sharpe=0.5))  # newer run of "a" replaces it
    reg.record_run(run("20261215-000000-bbb00003", name="b", sharpe=1.5))
    reg.record_run(run("20261215-000000-wfa00004", name="b", kind="walk_forward", sharpe=None))
    reg.record_run(run("20261215-000000-hol00005", name="c", sharpe=9.0, holdout=True))
    reg.record_run(run("20261215-000000-rep00006", name="d", kind="reproduce", sharpe=9.0))
    board = reg.leaderboard()
    assert list(board["run_id"]) == [
        "20261215-000000-bbb00003",
        "20261215-000000-new00002",
        "20261215-000000-wfa00004",
    ]
    assert (board["checks_passed"].iloc[0], board["checks_failed"].iloc[0]) == (1, 1)
    path = reg.export_csv(tmp_path / "out" / "runs.csv")
    assert len(pd.read_csv(path)) == 6


def test_champion_from_promotions(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    assert reg.champion() is None
    reg.record_promotion("promote", "r1")
    assert reg.champion() == "r1"
    reg.record_promotion("promote", "r2", previous_run_id="r1")
    reg.record_promotion("demote", "r2", previous_run_id="r1", reason="drawdown")
    assert reg.champion() == "r1"
    reg.record_promotion("demote", "r1")  # to cash
    assert reg.champion() is None
    with pytest.raises(ValueError, match="promotion action"):
        reg.record_promotion("crown", "r1")


def test_new_run_id() -> None:
    when = datetime(2026, 12, 15, 17, 4, 5, tzinfo=UTC)
    assert new_run_id("0123456789abcdef", when) == "20261215-170405-01234567"
    assert len(new_run_id("f" * 64)) == len("20261215-170405-ffffffff")


def test_model_runs_with_per_cost_metrics_sort_on_the_leaderboard(tmp_path: Path) -> None:
    reg = Registry(tmp_path / "r.db")
    reg.record_run(run("s1", name="strategy", sharpe=0.5))
    model = run("m1", name="model", kind="walk_forward")
    model.metrics.update({"sharpe": {"1.0": 0.9, "1.5": 0.4, "2.0": -0.1}, "total_return": {"1.0": 0.2}})
    reg.record_run(model)
    board = reg.leaderboard()
    assert board["name"].tolist() == ["model", "strategy"]
    assert board["sharpe"].tolist() == [0.9, 0.5]
    assert board.loc[0, "total_return"] == 0.2
    assert at_1x({1.0: 3.0}) == 3.0
    assert at_1x(None) is None
