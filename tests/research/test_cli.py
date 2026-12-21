"""`wf backtest`, `wf run`, `wf compare`, `wf reproduce` against a mock cache in a temp folder."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from tests.data.mock_api import MockApi, config_for, make_context
from walkforward.cli import app
from walkforward.config import SystemConfig
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe
from walkforward.research import cli
from walkforward.research.evaluator import HoldoutResult
from walkforward.research.registry import Registry

runner = CliRunner()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SystemConfig:
    api = MockApi()
    online = make_context(tmp_path, api)
    service.fetch(
        online, ["SPY", "AAPL", "MSFT"], date(2016, 1, 4), date(2016, 6, 30), Timeframe.DAY1, Feed.SIP
    )
    online.close()
    base = config_for(tmp_path)
    research = base.research.model_copy(
        update={
            "registry": tmp_path / "experiments" / "registry.db",
            "runs_dir": tmp_path / "experiments" / "runs",
            "reports_dir": tmp_path / "reports",
            "bootstrap_samples": 20,
            "random_entry_samples": 10,
        }
    )
    sys_cfg = base.model_copy(update={"research": research})
    monkeypatch.setattr(cli, "_system", lambda: sys_cfg)
    monkeypatch.setattr(cli, "_data", lambda s: make_context(tmp_path, api, offline=True))
    monkeypatch.setattr(cli, "_today", lambda: date(2030, 1, 1))
    monkeypatch.delenv("WF_AUTHOR", raising=False)
    return sys_cfg


def write_config(tmp_path: Path, **kw: object) -> Path:
    cfg = {
        "name": "cli_test",
        "strategy": "rsi2",
        "params": {"trend_sma": 20, "exit_sma": 0},
        "symbols": "AAPL,MSFT",
        "timeframe": "1Day",
        "start": "2016-01-04",
        "end": "2016-06-30",
        "sweep": {"entry_below": [5, 10]},
        "walk_forward": {"train_months": 3, "test_months": 1},
        **kw,
    }
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return path


def test_backtest_compare_reproduce(env: SystemConfig, tmp_path: Path) -> None:
    cfg = write_config(tmp_path)
    out = runner.invoke(app, ["backtest", "--config", str(cfg)])
    assert out.exit_code == 0, out.output
    assert "cli_test (rsi2, backtest)" in out.output
    assert "checks: beats_benchmark=" in out.output
    assert "report:" in out.output
    registry = Registry(env.research.registry)
    (run,) = registry.runs()["run_id"]
    assert registry.get_run(run).author == "human"
    assert (env.research.registry.parent / "runs.csv").exists()
    fast = runner.invoke(app, ["backtest", "-c", str(cfg), "--fast", "--no-report", "--author", "agent"])
    assert fast.exit_code == 0, fast.output
    assert "report:" not in fast.output
    board = runner.invoke(app, ["compare"])
    assert board.exit_code == 0
    assert "cli_test" in board.output
    assert "trials logged:" in board.output
    rep = runner.invoke(app, ["reproduce", run[:20]])
    assert rep.exit_code == 0, rep.output
    assert "result: identical" in rep.output


def test_walk_forward_command(env: SystemConfig, tmp_path: Path) -> None:
    out = runner.invoke(app, ["run", "--config", str(write_config(tmp_path)), "--no-report"])
    assert out.exit_code == 0, out.output
    assert "walk_forward" in out.output


def test_reproduce_detects_a_different_result(env: SystemConfig, tmp_path: Path) -> None:
    runner.invoke(app, ["backtest", "-c", str(write_config(tmp_path)), "--fast", "--no-report"])
    registry = Registry(env.research.registry)
    run = registry.runs()["run_id"].iloc[0]
    with registry._connect() as con:
        con.execute("UPDATE runs SET fingerprint = 'x', data_hash = 'y', git_commit = 'z'")
    out = runner.invoke(app, ["reproduce", run])
    assert out.exit_code == 1
    assert "DIFFERENT" in out.output
    assert "CHANGED" in out.output
    assert "z ->" in out.output


def test_user_errors(env: SystemConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    missing = runner.invoke(app, ["backtest", "-c", str(tmp_path / "nope.yaml")])
    assert missing.exit_code == 1
    assert "error:" in missing.output
    monkeypatch.setattr(cli, "_today", lambda: date(2016, 8, 1))  # cutoff 2016-02-01
    holdout = runner.invoke(app, ["backtest", "-c", str(write_config(tmp_path))])
    assert holdout.exit_code == 1
    assert "research cutoff" in holdout.output
    allowed = runner.invoke(
        app, ["backtest", "-c", str(write_config(tmp_path)), "--include-holdout", "--fast"]
    )
    assert allowed.exit_code == 0, allowed.output
    assert "[HOLDOUT]" in allowed.output
    unknown = runner.invoke(app, ["reproduce", "nope"])
    assert unknown.exit_code == 1
    assert "no run 'nope'" in unknown.output
    monkeypatch.setattr(cli, "_today", lambda: date(2030, 1, 1))
    uncached = runner.invoke(app, ["backtest", "-c", str(write_config(tmp_path, symbols="QQQ"))])
    assert uncached.exit_code == 1
    assert "wf fetch" in uncached.output


def test_compare_empty(env: SystemConfig) -> None:
    out = runner.invoke(app, ["compare"])
    assert "no runs yet" in out.output


def test_formatting_helpers() -> None:
    assert cli._f(None, ".2f") == "n/a"
    assert cli._f(float("nan"), ".2f") == "n/a"
    assert cli._f("x", ".2f") == "n/a"
    assert cli._f(1.234, ".1f") == "1.2"
    assert cli._author("bob") == "bob"


def test_evaluate_command(env: SystemConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    result = runner.invoke(app, ["evaluate", "--candidate", "nope"])
    assert result.exit_code == 1
    assert "no run 'nope'" in result.output

    shown = HoldoutResult(
        candidate="k", run_id="r", passed=False, sharpe=0.1, sharpe_2x=0.0, total_return=0.01,
        total_return_2x=-0.01, max_drawdown=-0.05, trades=3, spy_sharpe=1.0, spy_return=0.05,
        research_sharpe=0.9, start="2029-07-02", end="2029-12-31", sessions=126, reasons=["3 trades < 10"],
    )  # fmt: skip
    monkeypatch.setattr(cli, "evaluate", lambda *a: shown)
    result = runner.invoke(app, ["evaluate", "--candidate", "r"])
    assert result.exit_code == 0, result.output
    assert "FAIL" in result.output
    assert "failed: 3 trades < 10" in result.output


def test_phases_command(env: SystemConfig, tmp_path: Path) -> None:
    """`wf phases` combines stored runs; an unknown run is a user error."""
    for warmup in (0, 1):
        cfg = write_config(tmp_path, name=f"cli_phase_{warmup}", warmup_sessions=warmup, sweep={})
        out = runner.invoke(app, ["backtest", "-c", str(cfg), "--fast", "--no-report"])
        assert out.exit_code == 0, out.output
    ids = sorted(Registry(env.research.registry).runs()["run_id"])
    assert len(ids) == 2
    out = runner.invoke(app, ["phases", *ids])
    assert out.exit_code == 0, out.output
    assert "phase-averaged book (2)" in out.output
    bad = runner.invoke(app, ["phases", ids[0], "nope"])
    assert bad.exit_code == 1
    assert "no stored daily equity" in bad.output
