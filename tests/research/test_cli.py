"""`wf backtest`, `wf run`, `wf compare`, `wf reproduce` against a mock cache in a temp folder."""

from __future__ import annotations

import os
import shutil
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import yaml
from typer.testing import CliRunner

from tests.data.mock_api import config_for, make_context
from tests.research.test_runner import BondApi
from walkforward.cli import app
from walkforward.config import SystemConfig, config_hash, load_config, load_run_config
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.container import CONTAINER_VARIABLE, SERVICE_ALIVE_SECONDS
from walkforward.data.corporate_actions import FIX_COLUMNS
from walkforward.data.sources.base import empty_actions
from walkforward.monitoring.heartbeat import write_heartbeat
from walkforward.research import cli
from walkforward.research.evaluator import HoldoutResult
from walkforward.research.registry import Registry
from walkforward.research.runner import Experiment, Reproduction, resolve

runner = CliRunner()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SystemConfig:
    api = BondApi()
    online = make_context(tmp_path, api)
    service.fetch(
        online, ["SPY", "AAPL", "MSFT", "TLT"], date(2016, 1, 4), date(2016, 6, 30), Timeframe.DAY1, Feed.SIP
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
    assert "A high place is not a pass" in board.output
    rep = runner.invoke(app, ["reproduce", run[:20]])
    assert rep.exit_code == 0, rep.output
    assert "result: identical" in rep.output


def test_a_run_with_too_low_costs_is_refused(env: SystemConfig, tmp_path: Path) -> None:
    for command in ("backtest", "run"):
        cfg = write_config(tmp_path, costs={"half_spread_bps": 1.0})
        out = runner.invoke(app, [command, "-c", str(cfg)])
        assert out.exit_code == 1
        assert "error: cli_test: costs below the rules: half_spread_bps 1 below 4" in out.output
    assert Registry(env.research.registry).runs().empty


def test_too_low_costs_are_refused_before_data_are_loaded(
    env: SystemConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def opened(system: SystemConfig) -> None:
        raise AssertionError("data were opened")

    monkeypatch.setattr(cli, "_data", opened)
    for symbols, said in (("AAPL,MSFT", "multiplier 0.5 below 1"), ("US_BROAD:mid", "without a cost table")):
        cfg = write_config(tmp_path, symbols=symbols, costs={"multiplier": 0.5})
        out = runner.invoke(app, ["backtest", "-c", str(cfg)])
        assert out.exit_code == 1
        assert said in out.output


def test_an_approved_cost_by_symbol_may_be_repeated(
    env: SystemConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    costs = env.costs.model_copy(update={"half_spread_by_symbol": {"AAPL": 1.0}})
    monkeypatch.setattr(cli, "_system", lambda: env.model_copy(update={"costs": costs}))
    cfg = write_config(tmp_path, costs={"half_spread_by_symbol": {"AAPL": 1.0}})
    out = runner.invoke(app, ["backtest", "-c", str(cfg), "--fast", "--no-report"])
    assert out.exit_code == 0, out.output


def test_an_approved_cost_table_is_a_floor_too(
    env: SystemConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    costs = env.costs.model_copy(update={"half_spread_by_symbol": {"AAPL": 7.0}})
    monkeypatch.setattr(cli, "_system", lambda: env.model_copy(update={"costs": costs}))
    cfg = write_config(tmp_path, costs={"half_spread_by_symbol": {}})
    out = runner.invoke(app, ["backtest", "-c", str(cfg), "--fast"])
    assert "AAPL 4 below 7" in out.output


def test_the_board_says_how_many_runs_paid_too_little() -> None:
    row = {
        "name": "a", "kind": "backtest", "sharpe": 1.0, "spy_sharpe": 0.8, "total_return": 0.1, "spy_return": 0.1,
        "max_drawdown": -0.1, "trades": 5, "deflated_sharpe": 0.5, "checks_passed": 1, "checks_failed": 0,
        "run_id": "r-1", "low_costs": "",
    }  # fmt: skip
    cheap = row | {"run_id": "r-2", "low_costs": "NOT ALLOWED: multiplier 0 below 1"}
    fund = row | {"run_id": "r-3", "low_costs": "approved: half_spread_bps 2 below 4"}
    assert "paid less" not in cli.leaderboard_text(pd.DataFrame([row]), 5)
    text = cli.leaderboard_text(pd.DataFrame([row, fund, cheap]), 2)
    assert "r-3  costs approved: half_spread_bps 2 below 4" in text
    assert "r-2" not in text  # below the limit, but never silent:
    assert "1 run paid less than the cost rules allow and ranks last: a" in text


def test_a_run_selects_a_broad_universe_band(env: SystemConfig, tmp_path: Path) -> None:
    """`symbols: tb:large`: the strategy trades that band's members, and the run reproduces."""
    row = {"effective_date": date(2016, 2, 1), "decision_date": date(2016, 1, 29), "rank": 101}
    folder = tmp_path / "universe" / "tb"
    folder.mkdir(parents=True)
    members = pd.DataFrame([{**row, "symbol": "MSFT", "dollar_volume": 1e9, "close": 50.0}])
    members.to_parquet(folder / "large.parquet")
    empty_actions().to_parquet(folder / "inherited_actions.parquet")
    pd.DataFrame(columns=list(FIX_COLUMNS)).to_parquet(folder / "action_fixes.parquet")
    ended = {"symbol": ["MSFT"], "last_session": [date(2026, 1, 2)], "cause": ["calm"], "loss": [0.0]}
    pd.DataFrame(ended).to_parquet(folder / "endings.parquet")
    kw = {"strategy": "xs_reversal", "params": {"n_long": 1}, "symbols": "tb:large", "sweep": {}}
    out = runner.invoke(app, ["backtest", "-c", str(write_config(tmp_path, **kw)), "--fast", "--no-report"])
    assert out.exit_code == 0, out.output
    registry = Registry(env.research.registry)
    (run,) = registry.runs()["run_id"]
    fills = pd.read_parquet(next((env.research.runs_dir / run).glob("fills*")))
    assert set(fills["symbol"]) == {"MSFT"}
    assert "result: identical" in runner.invoke(app, ["reproduce", run]).output


def test_reproduce_says_when_a_run_left_dead_tickers_open(env: SystemConfig, tmp_path: Path) -> None:
    out = runner.invoke(app, ["backtest", "-c", str(write_config(tmp_path)), "--fast", "--no-report"])
    assert out.exit_code == 0, out.output
    (run,) = Registry(env.research.registry).runs()["run_id"]
    assert "dead tickers" not in runner.invoke(app, ["reproduce", run]).output
    record = Registry(env.research.registry).get_run(run)
    symbol, last = record.config["run"]["symbols"].split(",")[0], date.fromisoformat(str(record.start))
    folder = tmp_path / "universe" / "us_broad"
    folder.mkdir(parents=True)
    ended = {"symbol": [symbol], "last_session": [last], "cause": ["calm"], "loss": [0.0]}
    pd.DataFrame(ended).to_parquet(folder / "endings.parquet")
    again = runner.invoke(app, ["reproduce", run]).output
    assert "dead tickers: not settled, as in the run" in again
    assert "result: identical" in again


def test_existing_configs_keep_their_hashes() -> None:
    """Selecting a broad universe added no config field: strategy versions and run IDs are unchanged."""
    root = Path(__file__).resolve().parents[2] / "configs"
    known = {
        "xs_reversal": "ec08b5c455c0eec6c2a37b55b3a4f9c3210ea510335cf6eb74341378b26e00bb",
        "orb": "72176c9a3d7521598b4111ce02444833e9f1e63d68deec7c3fb00e223a3cf519",
    }
    for name, expected in known.items():
        assert config_hash(load_run_config(root / "strategies" / f"{name}.yaml")) == expected
    system = load_config(root / "system.yaml", SystemConfig)
    # This one changes with every edit of system.yaml: update it then, after checking that the hashes above
    # and the resolved one below stay the same (last: 2026-12-25, `data.lost_files_*`, `backup.daily`).
    # The system config holds paths, which are written with the platform's separator
    windows = os.name == "nt"
    assert config_hash(system) == (
        "db533c571f3e67fca3fccdcb1d5c1f9a5d8ee22e58f782fba2eb7545407e5282"
        if windows
        else "b07396f3d6026579cd37034ece12b9a53360ce198e6ecde01a2474231682deba"
    )
    resolved = resolve(load_run_config(root / "strategies" / "xs_reversal.yaml"), system, date(2026, 12, 21))
    assert resolved.hash == (
        "c4265eb1765fb3fdbc2ddd151681e1cf7c6185f6b5a7c77fbb39ca6145de3f45"
        if windows
        else "a816c4ef91de940009e5ab03a5181d59d4a08ce09d7bdbed930ca8c8605b2cce"
    )


def test_walk_forward_command(env: SystemConfig, tmp_path: Path) -> None:
    out = runner.invoke(app, ["run", "--config", str(write_config(tmp_path)), "--no-report"])
    assert out.exit_code == 0, out.output
    assert "walk_forward" in out.output
    bad = runner.invoke(app, ["run", "--config", str(write_config(tmp_path)), "--workers", "0"])
    assert bad.exit_code == 1
    assert "at least 1" in bad.output


def test_run_reads_the_number_of_workers(
    env: SystemConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--workers`, else the environment variable, else 1; `wf backtest` uses neither."""
    seen: list[int] = []

    class Seen(Experiment):
        def __init__(self, *args: Any, workers: int = 1, **kw: Any) -> None:
            seen.append(workers)
            super().__init__(*args, **kw)

    monkeypatch.setattr(cli, "Experiment", Seen)
    monkeypatch.delenv(cli.WORKERS_VARIABLE, raising=False)
    command = ["run", "--config", str(write_config(tmp_path)), "--no-report"]
    runner.invoke(app, command)
    monkeypatch.setenv(cli.WORKERS_VARIABLE, "3")
    runner.invoke(app, command)
    runner.invoke(app, [*command, "--workers", "2"])
    runner.invoke(app, ["backtest", *command[1:], "--fast"])
    assert seen == [1, 3, 2, 1]
    monkeypatch.setenv(cli.WORKERS_VARIABLE, "many")
    wrong = runner.invoke(app, command)
    assert (wrong.exit_code, len(seen)) == (1, 4)
    assert "WF_RESEARCH_WORKERS" in wrong.output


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
    assert "(recorded with commit z, repeated with " in out.output
    assert "cash_in_lieu" not in out.output  # no split here


def test_reproduce_names_cash_in_lieu(
    env: SystemConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(app, ["backtest", "-c", str(write_config(tmp_path)), "--fast", "--no-report"])
    run = Registry(env.research.registry).runs()["run_id"].iloc[0]
    found = {"cash_in_lieu": True}
    monkeypatch.setattr(
        cli, "reproduce", lambda original, ctx: Reproduction(original, "x", "y", "new", **found)
    )
    out = runner.invoke(app, ["reproduce", run])
    assert out.exit_code == 1
    assert "repeated with new)" in out.output
    assert "first difference in the fills: `cash_in_lieu`" in out.output
    assert "stored fills" not in out.output
    found = {"no_stored_fills": True}
    out = runner.invoke(app, ["reproduce", run])
    assert out.exit_code == 1
    assert "the stored fills aren't here, so the reason can't be named" in out.output
    assert "cash_in_lieu" not in out.output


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

    asked: list[list[str]] = []

    def fake(*args: Any) -> HoldoutResult:
        args[6]("an earlier look at another family")
        asked.append(list(args[7]))
        return shown

    monkeypatch.setattr(cli, "evaluate", fake)
    result = runner.invoke(app, ["evaluate", "--candidate", "r"])
    assert result.exit_code == 0, result.output
    assert "an earlier look at another family" in result.output
    named = ["--not-the-same-idea", "one", "--not-the-same-idea", "two"]
    assert runner.invoke(app, ["evaluate", "--candidate", "r", *named]).exit_code == 0
    assert asked == [[], ["one", "two"]]
    assert runner.invoke(app, ["evaluate", "--candidate", "r", "--not-the-same-idea"]).exit_code == 2
    assert "FAIL" in result.output
    assert "failed: 3 trades < 10" in result.output


def test_evaluate_outside_a_container_is_refused_while_the_services_run(
    env: SystemConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(CONTAINER_VARIABLE, raising=False)  # the dev image sets it
    beat = tmp_path / "logs" / "heartbeat" / "runner.json"
    write_heartbeat(beat, datetime.now(UTC))
    result = runner.invoke(app, ["evaluate", "--candidate", "nope"])
    assert result.exit_code == 1
    assert "the runner service is using" in result.output
    assert "stop all services first" in result.output
    assert "fetching" not in result.output
    assert not env.research.registry.exists()  # not even opened
    monkeypatch.setenv(CONTAINER_VARIABLE, "1")
    assert "no run 'nope'" in runner.invoke(app, ["evaluate", "--candidate", "nope"]).output
    monkeypatch.delenv(CONTAINER_VARIABLE)
    write_heartbeat(beat, datetime.now(UTC) - timedelta(seconds=SERVICE_ALIVE_SECONDS + 60))  # stopped
    assert "no run 'nope'" in runner.invoke(app, ["evaluate", "--candidate", "nope"]).output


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


# ---------------------------------------------------------------- wf study
ENTRY = """# 2027-01-05: gaps

Text, and another block:

```yaml
unrelated: 1
```

```yaml
main_test:
  name: cli_test
  rule: buy after a dip
  test: mean daily net return minus SPY's above zero
  benchmark: SPY
  points: 3
  start: 2016-01-04
  end: 2016-06-30
  bars: [cost_stress]
  data_seen: none
  capped_gain: false
  config: cfg.yaml
```
"""


@pytest.fixture
def repo(env: SystemConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A git repository with a committed study and its strategy config."""
    budget = env.study_budget.model_copy(update={"start": date(2020, 1, 1)})
    monkeypatch.setattr(cli, "_system", lambda: env.model_copy(update={"study_budget": budget}))
    monkeypatch.chdir(tmp_path)
    (tmp_path / cli.JOURNAL).mkdir(parents=True)
    (tmp_path / cli.JOURNAL / "gaps.md").write_text(ENTRY, encoding="utf-8")
    write_config(tmp_path)
    (tmp_path / "configs").mkdir()
    configs = Path(__file__).resolve().parents[2] / "configs"
    for name in ("daily_close_fixes.csv", "added_actions.yaml", "dividend_corrections.yaml"):
        shutil.copy(configs / name, tmp_path / "configs")
    git("init", "-q")
    commit()
    return tmp_path


def git(*args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True)


def commit() -> None:
    git("add", "docs", "cfg.yaml")
    git("commit", "-q", "-m", "a study")


def register(study: str = "gaps", *args: str) -> str:
    return runner.invoke(app, ["study", "register", study, *args]).output


def test_register_and_run_a_main_test(repo: Path) -> None:
    out = register()
    assert "gaps: main test cli_test registered for 3 points; it needs p <= 0.0015 and cost_stress" in out
    assert "197 points left this year" in out
    assert "one a study" in register()
    assert "run it as that study" in runner.invoke(app, ["backtest", "-c", "cfg.yaml"]).output
    ran = runner.invoke(app, ["backtest", "-c", "cfg.yaml", "--no-report", "--study", "gaps"])
    assert ran.exit_code == 0, ran.output
    assert "main test gaps: " in ran.output
    assert "RESEARCH PASS" not in ran.output  # half a year is too short
    listed = runner.invoke(app, ["study", "list"]).output
    assert "3 of 200 points spent" in listed
    assert "gaps  cli_test vs SPY  3 points" in listed


def test_a_main_test_against_cash(repo: Path) -> None:
    entry = ENTRY.replace("benchmark: SPY", "benchmark: cash\n  risk_premium: none, long only for days")
    (repo / cli.JOURNAL / "gaps.md").write_text(entry, encoding="utf-8")
    commit()
    assert "needs the T-bill yields in data/reference/bill_rates.parquet" in register()  # costs nothing
    bills = pd.DataFrame({"bill_13w": 0.3}, pd.bdate_range("2015-12-01", "2016-06-30"))
    (repo / "data" / "reference").mkdir(parents=True, exist_ok=True)
    bills.to_parquet(repo / "data" / "reference" / "bill_rates.parquet")
    assert "registered for 3 points" in register()
    assert "197 points left" not in register()  # already registered
    ran = runner.invoke(app, ["backtest", "-c", "cfg.yaml", "--no-report", "--study", "gaps"])
    assert ran.exit_code == 0, ran.output
    assert "main test gaps: " in ran.output
    assert "cli_test vs cash" in runner.invoke(app, ["study", "list"]).output


def test_too_low_costs_are_refused_before_points_are_spent(repo: Path, env: SystemConfig) -> None:
    write_config(repo, costs={"multiplier": 0.5})
    commit()
    assert "costs below the rules: multiplier 0.5 below 1" in register()
    assert Registry(env.research.registry).studies().empty


def test_missing_bond_bars_are_refused_before_points_are_spent(
    repo: Path, env: SystemConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    budget = cli._system().study_budget.model_copy(update={"bonds": "IEF"})
    monkeypatch.setattr(cli, "_system", lambda: env.model_copy(update={"study_budget": budget}))
    assert "IEF" in register()
    assert Registry(env.research.registry).studies().empty


def test_exploration_says_so(env: SystemConfig, tmp_path: Path) -> None:
    out = runner.invoke(app, ["backtest", "-c", str(write_config(tmp_path)), "--fast", "--no-report"]).output
    assert "main test: none (exploration: never a pass)" in out
    assert "deflated_sharpe=" not in out
    assert "information only" in out


def test_register_refuses_what_is_not_committed(repo: Path) -> None:
    (repo / cli.JOURNAL / "new.md").write_text(ENTRY, encoding="utf-8")
    assert "new.md isn't committed" in register("new")
    write_config(repo, seed=8)
    assert "cfg.yaml has changes that aren't committed" in register()
    assert "only a person's study" in register("gaps", "--author", "agent")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("main_test:", "main:", "declares 0 main tests"),
        ("unrelated: 1", "main_test: {}", "declares 2 main tests"),
        ("start: 2016-01-04", "start: 2016-02-04", "name, start and end must be"),
        ("benchmark: SPY", "benchmark: QQQ", "tests against SPY or cash"),
        ("benchmark: SPY", "benchmark: cash", "risk_premium: needed"),
        ("end: 2016-06-30", "end: 2029-08-01", "after the research cutoff 2029-07-01"),
        ("points: 3", "points: 4", "one of"),
    ],
)
def test_register_refuses_a_wrong_declaration(repo: Path, old: str, new: str, message: str) -> None:
    (repo / cli.JOURNAL / "gaps.md").write_text(ENTRY.replace(old, new), encoding="utf-8")
    commit()
    assert message in register()


def test_a_long_hold_is_refused_before_data_or_points(
    repo: Path, env: SystemConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repo / "configs").mkdir(exist_ok=True)
    (repo / "configs" / "long_holds.yaml").write_text(
        "{max_holding_days: 20, min_rounds: 10, note_below_blocks: 50}", encoding="utf-8"
    )
    write_config(repo, long_hold={"max_holding_days": 10})
    commit()
    assert "a main test can't take a long_hold" in register()
    assert Registry(env.research.registry).studies().empty
    monkeypatch.setattr(cli, "_data", lambda s: pytest.fail("loaded data"))
    for command, message in (
        (["run", "-c", "cfg.yaml"], "a walk-forward run can't take"),
        (["backtest", "-c", "cfg.yaml", "--study", "gaps"], "a main test can't take"),
        (["backtest", "-c", "cfg.yaml", "--include-holdout"], "a run on the holdout can't take"),
    ):
        out = runner.invoke(app, command)
        assert out.exit_code == 1
        assert message in out.output


def test_the_leaderboard_names_runs_that_held_longer_than_trading_may() -> None:
    row = {"name": "months", "kind": "backtest", "checks_passed": 1, "checks_failed": 0, "run_id": "r",
           "sharpe": 1.0, "spy_sharpe": 1.0, "total_return": 0.1, "spy_return": 0.1, "max_drawdown": -0.1,
           "trades": 3, "deflated_sharpe": 0.1, "low_costs": ""}  # fmt: skip
    long = cli.leaderboard_text(pd.DataFrame([{**row, "max_hold": 60}]), 30)
    assert "research only: months (60)" in long
    assert "research only" not in cli.leaderboard_text(pd.DataFrame([{**row, "max_hold": 5}]), 30)
