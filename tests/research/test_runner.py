"""The experiment runner: resolve, load, run, evaluate, record, reproduce."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.data.mock_api import MockApi, config_for, make_context
from tests.engine.conftest import CAL, daily, sessions
from walkforward.config import RunConfig, SystemConfig, load_system_config
from walkforward.data import service
from walkforward.data.bars import Feed, Timeframe
from walkforward.data.sources.base import ACTION_COLUMNS
from walkforward.research import runner
from walkforward.research.registry import Registry
from walkforward.research.splits import HoldoutError, walk_forward_windows
from walkforward.strategies.base import ADJ_FACTOR, Context

REPO_ROOT = Path(__file__).resolve().parents[2]
D = sessions(date(2023, 1, 3), 300)
TODAY = date(2030, 1, 1)
WHEN = datetime(2026, 12, 15, 12, tzinfo=UTC)


def system(tmp_path: Path) -> SystemConfig:
    cfg = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    research = cfg.research.model_copy(
        update={
            "registry": tmp_path / "experiments" / "registry.db",
            "runs_dir": tmp_path / "experiments" / "runs",
            "reports_dir": tmp_path / "reports",
            "bootstrap_samples": 50,
            "random_entry_samples": 20,
        }
    )
    return cfg.model_copy(update={"research": research})


def run_config(**kw: object) -> RunConfig:
    fields: dict[str, object] = {
        "name": "rsi2_test",
        "strategy": "rsi2",
        "params": {"trend_sma": 20, "exit_sma": 0, "entry_below": 20},
        "symbols": "A,B",
        "start": D[30],
        "end": D[-1],
        "seed": 5,
        **kw,
    }
    return RunConfig.model_validate(fields)


def walk(seed: int, n: int, start: float) -> list[float]:
    rng = np.random.default_rng(seed)
    return list(start * np.cumprod(1 + rng.normal(0.0005, 0.02, n)))


def inputs(days: list[date] = D) -> runner.RunInputs:
    bars = pd.concat([daily("A", days, walk(1, len(days), 50)), daily("B", days, walk(2, len(days), 80))])
    bars[ADJ_FACTOR] = 1.0
    spy = daily("SPY", days, walk(3, len(days), 400))
    empty = pd.DataFrame(columns=list(ACTION_COLUMNS))
    return runner.RunInputs(
        bars=bars,
        actions=empty,
        benchmark_bars=spy,
        benchmark_actions=empty,
        benchmark_adjusted=spy,
        calendar=CAL,
        data_hash="h" * 64,
        symbols=("A", "B"),
    )


def experiment(
    tmp_path: Path, cfg: RunConfig | None = None, inp: runner.RunInputs | None = None
) -> runner.Experiment:
    sys_cfg = system(tmp_path)
    resolved = runner.resolve(cfg or run_config(), sys_cfg, TODAY)
    return runner.Experiment(
        resolved, inp or inputs(), Registry(sys_cfg.research.registry), commit="abc", now=WHEN
    )


# ---------------------------------------------------------------- provenance and resolution
def test_git_commit(tmp_path: Path) -> None:
    commit = runner.git_commit(REPO_ROOT)
    if (REPO_ROOT / ".git").exists():
        assert len(commit.removesuffix("-dirty")) == 40
    assert runner.git_commit(tmp_path) == "unknown"  # not a repository


def test_git_commit_without_git(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> None:
        raise OSError("no git")

    monkeypatch.setattr(subprocess, "run", boom)
    assert runner.git_commit() == "unknown"


def test_frame_hash() -> None:
    a = pd.DataFrame({"x": [1.0, 2.0]})
    assert runner.frame_hash(a) == runner.frame_hash(a.copy())
    assert runner.frame_hash(a) != runner.frame_hash(pd.DataFrame({"x": [1.0, 2.5]}))
    assert runner.frame_hash(a.iloc[:0]) == runner.frame_hash(pd.DataFrame({"x": []}))
    assert runner.frame_hash(pd.Series([1.0], name="s"))


def test_resolve(tmp_path: Path) -> None:
    sys_cfg = system(tmp_path)
    r = runner.resolve(run_config(end=None), sys_cfg, date(2026, 12, 15))
    assert r.end == date(2026, 6, 15)
    assert not r.holdout
    assert r.portfolio == sys_cfg.portfolio
    with pytest.raises(HoldoutError):
        runner.resolve(run_config(end=date(2026, 12, 1)), sys_cfg, date(2026, 12, 15))
    held = runner.resolve(
        run_config(end=date(2026, 12, 1)), sys_cfg, date(2026, 12, 15), include_holdout=True
    )
    assert held.holdout
    with pytest.raises(ValueError, match="after the run's end"):
        runner.resolve(run_config(start=date(2026, 7, 1), end=None), sys_cfg, date(2026, 12, 15))
    over = runner.resolve(
        run_config(portfolio={"shorting_enabled": True}, costs={"multiplier": 2.0}), sys_cfg, TODAY
    )
    assert over.portfolio.shorting_enabled
    assert over.costs.multiplier == 2.0
    assert over.hash != r.hash
    assert runner.ResolvedRun.model_validate(over.model_dump(mode="json")) == over


# ---------------------------------------------------------------- single runs
def test_run_backtest_warmup_gate_and_trim(tmp_path: Path) -> None:
    exp = experiment(tmp_path)
    r = runner.run_backtest(exp.resolved, exp.inputs)
    first = pd.DatetimeIndex(r.equity.index).tz_convert("America/New_York")[0].date()
    assert first == D[30]  # equity starts at the run's start
    assert all(f.timestamp.tz_convert("America/New_York").date() > D[30] for f in r.portfolio.fills)
    warm = experiment(tmp_path, run_config(warmup_sessions=25))
    rw = runner.run_backtest(warm.resolved, warm.inputs)
    assert pd.DatetimeIndex(rw.equity.index).tz_convert("America/New_York")[0].date() == D[30]
    assert len(rw.portfolio.fills) >= len(r.portfolio.fills)  # indicators ready from the first session
    with pytest.raises(ValueError, match="no sessions"):
        runner.run_backtest(exp.resolved, exp.inputs, start=date(2023, 1, 1), end=date(2023, 1, 2))


def test_cost_multiplier_and_delay(tmp_path: Path) -> None:
    exp = experiment(tmp_path)
    base = runner.run_backtest(exp.resolved, exp.inputs)
    stressed = runner.run_backtest(exp.resolved, exp.inputs, cost_multiplier=2.0)
    assert base.portfolio.fills, "fixture should trade"
    assert stressed.portfolio.costs_paid > base.portfolio.costs_paid
    assert stressed.final_equity < base.final_equity
    delayed = runner.run_backtest(exp.resolved, exp.inputs, delay=1)
    assert delayed.strategy.endswith("+delay1")


def test_warmup_gate_passes_hooks() -> None:
    from tests.engine.conftest import Scripted

    calls: list[str] = []

    class Inner(Scripted):
        def on_start(self, ctx: Context) -> None:
            calls.append("start")

        def on_end(self, ctx: Context) -> None:
            calls.append("end")

    gate = runner.WarmupGate(Inner(lambda c, d: None, horizon="overnight"), D[1])
    assert gate.horizon == "overnight"
    assert gate.prepare(pd.DataFrame()) is None
    from walkforward.engine.backtest import Backtest

    Backtest(gate, daily("A", D[:3], [1.0, 1.0, 1.0])).run()
    assert calls == ["start", "end"]


# ---------------------------------------------------------------- evaluation
def test_backtest_records_everything(tmp_path: Path) -> None:
    cfg = run_config(sweep={"entry_below": [10, 20, 30]})
    exp = experiment(tmp_path, cfg)
    ev = exp.backtest()
    rec = Registry(system(tmp_path).research.registry).get_run(ev.run_id)
    assert rec == ev.record
    assert rec.run_id.startswith("20261215-120000-")
    assert (rec.kind, rec.git_commit, rec.data_hash, rec.feature_hash, rec.seed) == (
        "backtest",
        "abc",
        "h" * 64,
        "none",
        5,
    )
    assert rec.config == exp.resolved.model_dump(mode="json")
    names = [c.name for c in ev.checks]
    assert names == [
        "beats_benchmark",
        "deflated_sharpe",
        "cost_stress",
        "delay",
        "bootstrap_sharpe",
        "random_entry",
        "positive_months",
        "profit_concentration",
        "parameter_plateau",
    ]
    trials = exp.registry.trials(ev.run_id)
    assert sorted(trials["kind"]) == ["backtest", "diagnostic", "diagnostic", "sweep", "sweep", "sweep"]
    assert exp.registry.trial_count() == 4
    assert ev.dsr.trials == 4
    assert ev.sweep is not None
    assert list(ev.sweep.columns[:1]) == ["entry_below"]
    assert ev.stress is not None
    assert ev.stress.total_costs > ev.metrics.total_costs
    assert ev.metrics.trades == len(ev.trades) > 0
    assert list(ev.daily.columns) == ["strategy", "benchmark"]
    folder = Path(rec.artifacts_path)
    assert {p.name for p in folder.iterdir()} == {
        "resolved_config.json",
        "daily_equity.parquet",
        "fills.parquet",
        "trades.parquet",
        "summary.json",
    }
    assert json.loads((folder / "summary.json").read_text())["metrics"]["trials"] == 4
    report = Path(rec.report_path).read_text(encoding="utf-8")
    assert "rsi2_test" in report
    assert "Parameter sensitivity" in report
    assert rec.metrics["benchmark_sharpe"] == pytest.approx(ev.benchmark.sharpe)


def test_results_are_deterministic(tmp_path: Path) -> None:
    a = experiment(tmp_path / "a").backtest(report=False)
    b = experiment(tmp_path / "b").backtest(report=False)
    assert a.record.fingerprint == b.record.fingerprint
    assert a.record.run_id == b.record.run_id
    assert a.bootstrap == b.bootstrap
    assert a.random_entry == b.random_entry
    assert a.record.report_path == ""


def test_fast_mode_and_no_trades(tmp_path: Path) -> None:
    ev = experiment(tmp_path, run_config(params={"entry_below": 1, "trend_sma": 20})).backtest(
        robustness=False
    )
    assert [c.name for c in ev.checks] == ["beats_benchmark", "deflated_sharpe"]
    assert any("skipped" in n for n in ev.notes)
    assert any("champion" in n for n in ev.notes)
    assert ev.bootstrap is None


def test_champion_column(tmp_path: Path) -> None:
    exp = experiment(tmp_path)
    first = exp.backtest(robustness=False, report=False)
    exp.registry.record_promotion("promote", first.run_id)
    second = experiment(tmp_path, run_config(params={"trend_sma": 20, "exit_sma": 0, "entry_below": 30}))
    ev = second.backtest(robustness=False)
    assert ev.champion is not None
    assert ev.champion.total_return == pytest.approx(first.metrics.total_return, abs=1e-9)
    assert "champion" in ev.daily.columns
    assert "Champion" in Path(ev.record.report_path).read_text(encoding="utf-8")


def test_champion_missing_artifacts_or_no_overlap(tmp_path: Path) -> None:
    exp = experiment(tmp_path)
    first = exp.backtest(robustness=False, report=False)
    exp.registry.record_promotion("promote", first.run_id)
    later = experiment(tmp_path, run_config(start=D[200]), inputs())
    (Path(first.record.artifacts_path) / "daily_equity.parquet").unlink()
    assert later.backtest(robustness=False, report=False).champion is None


def test_walk_forward(tmp_path: Path) -> None:
    days = sessions(date(2021, 1, 4), 600)
    cfg = run_config(
        start=days[0],
        end=days[-1],
        sweep={"entry_below": [10, 30]},
        walk_forward={"train_months": 12, "test_months": 6},
    )
    exp = experiment(tmp_path, cfg, inputs(days))
    ev = exp.walk_forward()
    assert ev.record.kind == "walk_forward"
    assert ev.windows is not None
    assert len(ev.windows) == len(walk_forward_windows(days[0], days[-1], 12, 6))
    trials = exp.registry.trials(ev.run_id)
    assert (trials["kind"] == "walk_forward_train").sum() == 2 * len(ev.windows)
    assert (trials["kind"] == "walk_forward_test").sum() == len(ev.windows)
    assert ev.metrics.start == str(
        walk_forward_windows(days[0], days[-1], 12, 6)[0].test_start
    ) or ev.metrics.start > str(days[0])
    # Stitched: no jumps between windows (each continues from the last window's equity).
    eq = ev.daily["strategy"]
    assert (eq.pct_change().abs().dropna() < 0.2).all()
    assert "Walk-forward windows" in Path(ev.record.report_path).read_text(encoding="utf-8")
    assert [c.name for c in ev.checks][:2] == ["beats_benchmark", "deflated_sharpe"]


def test_walk_forward_too_short(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="too short"):
        experiment(tmp_path, run_config(walk_forward={"train_months": 60})).walk_forward()


def test_empty_run_is_an_error(tmp_path: Path) -> None:
    exp = experiment(tmp_path, run_config(start=date(2025, 1, 2), end=date(2025, 1, 31)))
    with pytest.raises(ValueError, match="no bars between"):
        exp.backtest()


# ---------------------------------------------------------------- loading from the cache, reproduce
def cached_context(tmp_path: Path) -> service.DataContext:
    api = MockApi()
    online = make_context(tmp_path, api)
    service.fetch(
        online, ["SPY", "QQQ", "AAPL", "MSFT"], date(2016, 1, 4), date(2016, 6, 30), Timeframe.DAY1, Feed.SIP
    )
    online.close()
    return make_context(tmp_path, api, offline=True)


def test_load_inputs_and_reproduce(tmp_path: Path) -> None:
    ctx = cached_context(tmp_path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    cfg = run_config(symbols="AAPL,MSFT", start=date(2016, 2, 1), end=date(2016, 6, 30), warmup_sessions=5)
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    inp = runner.load_inputs(ctx, resolved)
    assert inp.symbols == ("AAPL", "MSFT")
    assert (inp.bars[ADJ_FACTOR] == 1.0).all()
    first_bar = (
        pd.DatetimeIndex(inp.bars.index.get_level_values("timestamp"))
        .tz_convert("America/New_York")[0]
        .date()
    )
    assert first_bar < date(2016, 2, 1)  # warm-up history loaded
    assert len(inp.data_hash) == 64
    assert inp.universe is None
    again = runner.load_inputs(ctx, resolved)
    assert again.data_hash == inp.data_hash
    registry = Registry(sys_cfg.research.registry)
    ev = runner.Experiment(resolved, inp, registry, commit="abc").backtest(robustness=False, report=False)
    rep = runner.reproduce(registry.get_run(ev.run_id), ctx, commit="abc")
    assert rep.identical
    assert rep.same_data
    assert rep.same_code
    other = runner.reproduce(registry.get_run(ev.run_id), ctx, commit="def")
    assert not other.same_code
    assert other.identical


def test_load_inputs_with_universe_and_hedges(tmp_path: Path) -> None:
    ctx = cached_context(tmp_path)
    path = service.universe_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "effective_date": [date(2016, 2, 1), date(2016, 2, 1)],
            "decision_date": [date(2016, 1, 29)] * 2,
            "rank": [1, 2],
            "symbol": ["AAPL", "MSFT"],
            "dollar_volume": [1e9, 1e9],
            "close": [100.0, 50.0],
        }
    ).to_parquet(path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    cfg = run_config(
        strategy="xs_reversal",
        params={"hedge_symbols": ["QQQ"], "n_long": 1},
        symbols="universe",
        start=date(2016, 2, 1),
        end=date(2016, 6, 30),
        portfolio={"shorting_enabled": True},
    )
    inp = runner.load_inputs(ctx, runner.resolve(cfg, sys_cfg, TODAY))
    assert inp.symbols == ("AAPL", "MSFT", "QQQ")
    assert inp.universe is not None
    assert len(inp.universe) == 2


def test_reproduce_walk_forward(tmp_path: Path) -> None:
    ctx = cached_context(tmp_path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    cfg = run_config(
        symbols="AAPL",
        start=date(2016, 1, 4),
        end=date(2016, 6, 30),
        walk_forward={"train_months": 3, "test_months": 1},
    )
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    registry = Registry(sys_cfg.research.registry)
    ev = runner.Experiment(resolved, runner.load_inputs(ctx, resolved), registry, commit="abc").walk_forward(
        report=False
    )
    rep = runner.reproduce(registry.get_run(ev.run_id), ctx, commit="abc")
    assert rep.identical
    assert registry.trial_count() == len(registry.trials(ev.run_id))  # reproduce logged nothing here


def test_benchmark_runs_are_not_candidates(tmp_path: Path) -> None:
    cfg = run_config(strategy="buy_hold", params={"symbol": "A"}, symbols="A")
    exp = experiment(tmp_path, cfg)
    ev = exp.backtest(robustness=False, report=False)
    assert ev.checks[0].name == "beats_benchmark"
    assert ev.checks[0].passed is None
    assert exp.registry.trial_count() == 0
    assert len(exp.registry.trials(ev.run_id)) == 1  # still logged


# ---------------------------------------------------------------- opening-event runs
EVENT_DAYS = CAL.sessions(date(2027, 1, 4), date(2027, 1, 8))


def event_system(tmp_path: Path) -> SystemConfig:
    base = load_system_config(REPO_ROOT / "configs" / "system.yaml")
    events = base.events.model_copy(update={"store_dir": tmp_path / "events", "lookback": 20})
    return base.model_copy(update={"events": events})


def event_config(**events: object) -> RunConfig:
    return RunConfig.model_validate(
        {
            "name": "og", "strategy": "opening_gap", "params": {"min_gap": 0.03, "min_rvol": 2.0},
            "symbols": "A,B,C", "timeframe": "1Min", "feed": "iex", "start": "2027-01-04", "end": "2027-01-08",
            "events": {"minutes": 15, "min_abs_gap": 0.02, "min_rvol": 1.0, **events},
        }
    )  # fmt: skip


def write_scan(system: SystemConfig, *, end: str = "2027-01-08", lookback: int = 20) -> None:
    folder = system.events.store_dir
    folder.mkdir(parents=True, exist_ok=True)
    rows = [  # symbol, session, gap_k, rvol, member, flagged
        ("A", EVENT_DAYS[1], 0.05, 3.0, True, False),  # a candidate
        ("A", EVENT_DAYS[2], 0.01, 3.0, True, False),  # gap too small
        ("A", EVENT_DAYS[3], 0.05, 0.5, True, False),  # volume too low
        ("B", EVENT_DAYS[1], -0.04, 2.5, True, False),  # a candidate (gap down)
        ("B", EVENT_DAYS[2], 0.06, 3.0, False, False),  # not a member that day
        ("B", EVENT_DAYS[3], 0.06, 3.0, True, True),  # spin-off day
        ("C", EVENT_DAYS[4], 0.08, 4.0, True, False),  # a candidate, but C is filtered out by symbols below
        ("A", date(2026, 12, 31), 0.09, 9.0, True, False),  # before the run
    ]
    idx = pd.MultiIndex.from_tuples([(r[0], r[1]) for r in rows], names=["symbol", "session"])
    pd.DataFrame(
        {"gap_k": [r[2] for r in rows], "rvol": [r[3] for r in rows], "member": [r[4] for r in rows],
         "flagged": [r[5] for r in rows], "prev_close": 100.0, "rvol_base": 5e6, "market_scale": 40.0},
        index=idx,
    ).to_parquet(folder / "opening_15m.parquet")  # fmt: skip
    (folder / "opening_15m.json").write_text(json.dumps({"lookback": lookback, "end": end}), encoding="utf-8")


def test_event_bounds_check(tmp_path: Path) -> None:
    system = event_system(tmp_path)
    today = date(2027, 12, 31)
    runner.check_event_bounds(runner.resolve(event_config(), system, today))  # filter looser than the rules
    runner.check_event_bounds(
        runner.resolve(run_config(), system, today)
    )  # not an event run: nothing to check
    with pytest.raises(ValueError, match="would hide trades"):
        runner.check_event_bounds(runner.resolve(event_config(min_abs_gap=0.05), system, today))
    with pytest.raises(ValueError, match="would hide trades"):
        runner.check_event_bounds(runner.resolve(event_config(min_rvol=2.5), system, today))
    with pytest.raises(ValueError, match="window 15"):
        runner.check_event_bounds(runner.resolve(event_config(minutes=30), system, today))
    swept = event_config().model_copy(update={"sweep": {"min_gap": [0.03, 0.01]}})
    with pytest.raises(ValueError, match="would hide trades"):  # one swept set enters at 1%
        runner.check_event_bounds(runner.resolve(swept, system, today))
    orb = event_config().model_copy(update={"strategy": "orb", "params": {}})
    with pytest.raises(ValueError, match="isn't an opening-event strategy"):
        runner.check_event_bounds(runner.resolve(orb, system, today))


def test_event_candidates(tmp_path: Path) -> None:
    system = event_system(tmp_path)
    write_scan(system)
    resolved = runner.resolve(event_config(), system, date(2027, 12, 31))
    assert resolved.events is not None
    got = runner.event_candidates(resolved, EVENT_DAYS[0], EVENT_DAYS[-1])
    assert list(got.index) == [("A", EVENT_DAYS[1]), ("B", EVENT_DAYS[1]), ("C", EVENT_DAYS[4])]
    everyone = runner.resolve(event_config(members_only=False, min_rvol=0.0), system, date(2027, 12, 31))
    assert ("B", EVENT_DAYS[2]) in runner.event_candidates(everyone, EVENT_DAYS[0], EVENT_DAYS[-1]).index
    with pytest.raises(ValueError, match="not an opening-event run"):
        runner.event_candidates(
            runner.resolve(run_config(), system, date(2027, 12, 31)), EVENT_DAYS[0], EVENT_DAYS[-1]
        )
    write_scan(system, end="2027-01-07")
    with pytest.raises(ValueError, match="before the run's end"):
        runner.event_candidates(resolved, EVENT_DAYS[0], EVENT_DAYS[-1])
    write_scan(system, lookback=10)
    with pytest.raises(ValueError, match="re-scan"):
        runner.event_candidates(resolved, EVENT_DAYS[0], EVENT_DAYS[-1])


def test_event_inputs_are_sparse_with_a_clock(tmp_path: Path) -> None:
    from types import SimpleNamespace

    system = event_system(tmp_path)
    write_scan(system)
    resolved = runner.resolve(
        event_config().model_copy(update={"symbols": "A,B"}), system, date(2027, 12, 31)
    )

    def get_bars(
        symbols: list[str], start: date, end: date, tf: Timeframe, *, feed: Feed, offline: bool
    ) -> pd.DataFrame:
        frames = []
        for d in CAL.sessions(start, end):
            starts = list(CAL.bar_starts(d, Timeframe.MIN1))[:20]
            idx = pd.MultiIndex.from_arrays(
                [starts, [symbols[0]] * len(starts)], names=["timestamp", "symbol"]
            )
            frames.append(pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0,
                                        "volume": 1e6, "vwap": 100.0, "trade_count": 1.0}, index=idx))  # fmt: skip
        return pd.concat(frames)

    ctx = SimpleNamespace(cache=SimpleNamespace(get_bars=get_bars), calendar=CAL, config=system)
    bars, symbols, candidates = runner._event_bars(ctx, resolved, EVENT_DAYS[0], EVENT_DAYS[-1])  # type: ignore[arg-type]
    assert symbols == ["A", "B", "SPY"]  # C isn't in the run's symbols; SPY is the clock
    days = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    by_symbol = {s: sorted(set(days[bars.index.get_level_values("symbol") == s])) for s in symbols}
    assert by_symbol == {"A": [EVENT_DAYS[1]], "B": [EVENT_DAYS[1]], "SPY": EVENT_DAYS}
    spy = bars.xs("SPY", level="symbol")
    assert spy["prev_close"].isna().all()  # the clock never trades: no event context
    assert (bars.xs("A", level="symbol")["prev_close"] == 100.0).all()
    a = bars.xs("A", level="symbol")
    assert (a["market_volume"] == a["volume"] * 40).all()  # IEX volume -> the market's, for fills and costs
    assert spy["market_volume"].isna().all()  # the clock keeps its own volume
    assert len(candidates) == 2
    assert bars.index.is_monotonic_increasing


def test_hash_unchanged_for_runs_without_events(tmp_path: Path) -> None:
    """Runs recorded before opening-event research keep their hashes (no `events` keys hashed)."""
    import hashlib

    system = event_system(tmp_path)
    plain = runner.resolve(run_config(), system, date(2027, 12, 31))
    assert plain.events is None
    payload = plain.model_dump(
        mode="json", exclude={"research": {"registry", "runs_dir", "reports_dir"}, "events": True}
    )
    assert "events" not in payload["run"]  # unset: left out of the dump (RunConfig's serializer)
    old = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert plain.hash == old
    with_events = runner.resolve(event_config(), system, date(2027, 12, 31))
    assert with_events.events == system.events
    moved = with_events.model_copy(
        update={"events": system.events.model_copy(update={"store_dir": Path("elsewhere")})}
    )
    assert moved.hash == with_events.hash  # where the scan lives doesn't change results


# ---------------------------------------------------------------- relative-gap event runs
def write_relative_scan(system: SystemConfig) -> None:
    """A version-2 scan: A gaps +5% raw on a +4% sector morning (residual +1%), B gaps +1% raw on a -3%
    sector morning (residual +4%)."""
    folder = system.events.store_dir
    folder.mkdir(parents=True, exist_ok=True)
    day = EVENT_DAYS[1]
    known = CAL.open_close(day)[0] + pd.Timedelta(minutes=15)
    idx = pd.MultiIndex.from_tuples([("A", day), ("B", day)], names=["symbol", "session"])
    pd.DataFrame(
        {"known_at": known, "gap_k": [0.05, 0.01], "rvol": 3.0, "member": True, "flagged": False,
         "prev_close": 100.0, "rvol_base": 5e6, "market_scale": 40.0, "sector": "XLK", "gap_mkt": [0.0, 0.0],
         "gap_sec": [0.04, -0.03], "beta_sec": 1.0, "resid_mkt": [0.05, 0.01], "resid_sec": [0.01, 0.04],
         "resid_beta": [0.01, 0.04]},
        index=idx,
    ).to_parquet(folder / "opening_15m.parquet")  # fmt: skip
    (folder / "opening_15m.json").write_text(
        json.dumps({"version": 2, "lookback": 20, "end": "2027-01-08"}), encoding="utf-8"
    )


def relative_config(basis: str = "sector", strategy_basis: str | None = None) -> RunConfig:
    cfg = event_config(gap_basis=basis)
    params = {**cfg.params, "gap_basis": strategy_basis or basis}
    return cfg.model_copy(update={"params": params})


def test_relative_event_bounds_and_candidates(tmp_path: Path) -> None:
    system = event_system(tmp_path)
    today = date(2027, 12, 31)
    runner.check_event_bounds(runner.resolve(relative_config(), system, today))
    with pytest.raises(ValueError, match="gap_basis 'sector' differs from the strategy's 'raw'"):
        runner.check_event_bounds(runner.resolve(relative_config("sector", "raw"), system, today))
    with pytest.raises(ValueError, match="differs from the strategy's 'market'"):
        runner.check_event_bounds(runner.resolve(event_config().model_copy(
            update={"params": {"min_gap": 0.03, "min_rvol": 2.0, "gap_basis": "market"}}), system, today))  # fmt: skip
    write_relative_scan(system)
    sector = runner.event_candidates(
        runner.resolve(relative_config(), system, today), EVENT_DAYS[0], EVENT_DAYS[-1]
    )
    assert list(sector.index) == [("B", EVENT_DAYS[1])]  # selected on the residual, not the raw gap
    raw = runner.event_candidates(
        runner.resolve(event_config(), system, today), EVENT_DAYS[0], EVENT_DAYS[-1]
    )
    assert list(raw.index) == [("A", EVENT_DAYS[1])]
    assert "resid_sec" not in raw.columns  # raw runs hash the candidates they hashed before
    write_scan(system)  # a version-1 table: no relative gaps
    with pytest.raises(ValueError, match="re-scan"):
        runner.event_candidates(
            runner.resolve(relative_config(), system, today), EVENT_DAYS[0], EVENT_DAYS[-1]
        )


def test_relative_event_bars_get_the_reference_after_the_window(tmp_path: Path) -> None:
    from types import SimpleNamespace

    system = event_system(tmp_path)
    write_relative_scan(system)
    resolved = runner.resolve(relative_config(), system, date(2027, 12, 31))

    def get_bars(
        symbols: list[str], start: date, end: date, tf: Timeframe, *, feed: Feed, offline: bool
    ) -> pd.DataFrame:
        frames = []
        for d in CAL.sessions(start, end):
            starts = list(CAL.bar_starts(d, Timeframe.MIN1))[:20]
            idx = pd.MultiIndex.from_arrays(
                [starts, [symbols[0]] * len(starts)], names=["timestamp", "symbol"]
            )
            frames.append(pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0,
                                        "volume": 1e6, "vwap": 100.0, "trade_count": 1.0}, index=idx))  # fmt: skip
        return pd.concat(frames)

    ctx = SimpleNamespace(cache=SimpleNamespace(get_bars=get_bars), calendar=CAL, config=system)
    bars, symbols, _ = runner._event_bars(ctx, resolved, EVENT_DAYS[0], EVENT_DAYS[-1])  # type: ignore[arg-type]
    assert symbols == ["B", "SPY"]
    b = bars.xs("B", level="symbol")["ref_gap"]
    assert b.iloc[:15].isna().all()  # unknown before 15 minutes after the open
    assert b.iloc[15:].tolist() == pytest.approx([-0.03] * 5)  # the sector's gap: raw 1% - residual 4%
    assert bars.xs("SPY", level="symbol")["ref_gap"].isna().all()
    raw = runner.resolve(event_config(), system, date(2027, 12, 31))
    plain, _, _ = runner._event_bars(ctx, raw, EVENT_DAYS[0], EVENT_DAYS[-1])  # type: ignore[arg-type]
    assert "ref_gap" not in plain.columns  # raw runs load the same bars as before
