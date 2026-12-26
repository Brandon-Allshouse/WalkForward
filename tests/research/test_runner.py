"""The experiment runner: resolve, load, run, evaluate, record, reproduce."""

from __future__ import annotations

import contextlib
import dataclasses
import json
import multiprocessing
import multiprocessing.connection
import os
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures.process import BrokenProcessPool
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import numpy as np
import pandas as pd
import pytest

from tests.data.conftest import store_actions
from tests.data.mock_api import MockApi, config_for, make_context
from tests.engine.conftest import CAL, daily, sessions
from walkforward.config import (
    NO_LOW_COSTS,
    LowCosts,
    RunConfig,
    StudyBudgetConfig,
    SystemConfig,
    config_hash,
    load_run_config,
    load_system_config,
)
from walkforward.data import service
from walkforward.data.added_actions import from_records, to_records
from walkforward.data.bars import NY, Feed, Timeframe, daily_timestamp
from walkforward.data.corporate_actions import FIX_COLUMNS, MISLISTED_RULE, MISLISTED_RULES, CacheMissError
from walkforward.data.earnings import TICKER_COLUMNS, EarningsStore, SessionMapper
from walkforward.data.sources.base import ACTION_COLUMNS, empty_actions
from walkforward.engine.backtest import STALE_NOTE, Backtest, Ending
from walkforward.engine.costs import DollarVolume
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import ExitReason, Order, Side
from walkforward.research import robustness, runner
from walkforward.research.cli import summary_text
from walkforward.research.deflated_sharpe import gain_test, without_exposure
from walkforward.research.holding import always_holding, positions
from walkforward.research.registry import MainTest, Registry, RunRecord
from walkforward.research.splits import HoldoutError, walk_forward_windows
from walkforward.strategies.base import ADJ_FACTOR, Context, Decision, Strategy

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


class Buys(Strategy):
    """Orders B on one session: shares or a target weight; sells it with the opposite sign."""

    name = "buys"
    horizon = "swing"

    def __init__(self, day: date, amount: float, *, weights: bool) -> None:
        self.day, self.amount, self.weights = day, amount, weights

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        if ctx.session != self.day:
            return None
        if self.weights:
            return {"A": 0.1, "B": self.amount}
        return [
            Order("A", Side.BUY, 1.0),
            Order("B", Side.BUY if self.amount > 0 else Side.SELL, abs(self.amount)),
        ]


@pytest.mark.parametrize("delay", [0, 1])
@pytest.mark.parametrize("weights", [True, False])
def test_a_stock_is_not_ordered_before_it_joins(
    weights: bool, delay: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run's bars hold every stock that was ever a member, also those that join later. What counts is the
    day of the decision, not that of a (delayed) fill."""
    inp = dataclasses.replace(inputs(), joined={"A": D[0], "B": D[40]})
    resolved = runner.resolve(
        run_config(symbols="A,B", warmup_sessions=5),
        load_system_config(REPO_ROOT / "configs" / "system.yaml"),
        TODAY,
    )

    def bought(day: date, amount: float = 0.05, inp: runner.RunInputs = inp) -> int:
        made = Buys(day, amount, weights=weights)
        monkeypatch.setattr(runner, "build_strategy", lambda *a: made)
        fills = runner.run_backtest(resolved, inp, delay=delay).fills
        return sum(s == "B" and side == "buy" for s, side in zip(fills["symbol"], fills["side"], strict=True))

    amount = 0.05 if weights else 1.0
    with pytest.raises(runner.NotYetMemberError, match=f"buys orders B on {D[39]}, .* only on {D[40]}"):
        bought(D[39], amount)
    with pytest.raises(runner.NotYetMemberError, match=f"buys orders B on {D[39]}"):
        bought(D[39], -amount)  # a short
    assert bought(D[40], amount) == 1
    assert bought(D[60], amount) == 1  # it may have left the list by then: only the first month counts
    assert bought(D[29], amount) == 0  # warm-up: nothing is ordered, so nothing is refused
    unknown = dataclasses.replace(inp, joined={"A": D[0]})
    assert bought(D[39], amount, unknown) == 1  # a fund or a fixed list
    if weights:
        assert bought(D[39], 0.0) == 0  # a weight of zero orders nothing


def test_a_list_run_that_does_not_ask_for_members_is_refused(tmp_path: Path) -> None:
    """Through `load_inputs`: buy and hold of a stock that joined in April, from February on."""
    ctx = cached_context(tmp_path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    path = tmp_path / "universe" / "universe.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    held = {"strategy": "buy_hold", "params": {"symbol": "AAPL"}, "warmup_sessions": 0}
    dates = {"start": date(2016, 2, 1), "end": date(2016, 6, 30)}

    def run(symbols: str, first: date) -> int:
        rows = [(date(2016, 2, 1), "MSFT"), (first, "AAPL")]
        pd.DataFrame(rows, columns=["effective_date", "symbol"]).to_parquet(path)
        resolved = runner.resolve(run_config(**held, **dates, symbols=symbols), sys_cfg, TODAY)
        inp = runner.load_inputs(service.bind_universe(ctx, symbols), resolved)
        registry = Registry(sys_cfg.research.registry)
        ev = runner.Experiment(resolved, inp, registry, commit="abc").backtest(robustness=False, report=False)
        return len(ev.fills)

    with pytest.raises(runner.NotYetMemberError, match="AAPL on 2016-02-01"):
        run("universe", date(2016, 4, 1))
    assert run("universe", date(2016, 2, 1)) > 0
    assert run("AAPL,MSFT", date(2016, 4, 1)) > 0  # a fixed list: the choice stands in the config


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


def test_a_registered_main_test_runs_once_as_its_study(tmp_path: Path) -> None:
    """Refusals come before anything runs; the verdict uses the gain over SPY and the entry sessions."""
    cfg, budget = run_config(), StudyBudgetConfig()
    main = MainTest(
        name=cfg.name, rule="r", test="gain over SPY above zero", benchmark="SPY", points=10, start=cfg.start,
        end=D[-1], bars=("cost_stress",), data_seen="none", config=Path("x.yaml"),
        capped_gain=False,
    )  # fmt: skip
    exp = experiment(tmp_path, cfg)
    exp.registry.register_study(
        "s1", main, budget.model_copy(update={"start": date(2026, 1, 1)}), commit="abc",
        config_hash=config_hash(cfg), at=WHEN,
    )  # fmt: skip
    with pytest.raises(ValueError, match="run it as that study"):
        exp.backtest()
    with pytest.raises(ValueError, match="run it as that study"):
        exp.walk_forward()
    exp.study = "s1"
    with pytest.raises(ValueError, match="needs the bond fund's daily returns"):
        exp.backtest()
    exp.bonds = bonds = bond_series()
    with pytest.raises(ValueError, match="without --fast"):
        exp.backtest(robustness=False)
    with pytest.raises(ValueError, match="no 2x-cost check"):
        exp.walk_forward()
    other = experiment(tmp_path, run_config(params={"trend_sma": 20, "exit_sma": 0, "entry_below": 30}))
    other.study = "s1"
    with pytest.raises(ValueError, match="isn't the registered one"):
        other.backtest()
    assert exp.registry.trials().empty
    ev = exp.backtest(report=False)
    got = ev.main_test
    assert got is not None
    daily = ev.daily.pct_change().dropna()
    first = ev.daily.iloc[0] / exp.resolved.portfolio.starting_cash - 1
    gain = np.array([first["strategy"] - first["benchmark"], *(daily["strategy"] - daily["benchmark"])])
    assert (got.sessions, got.events) == (len(ev.daily), ev.trades["entry_session"].nunique())
    spy = np.array([first["benchmark"], *daily["benchmark"]])
    held = held_by_hand(exp)
    used = pd.read_parquet(Path(ev.record.artifacts_path) / "main_test_returns.parquet")
    assert used["held"].to_numpy() == pytest.approx(held)
    assert held.any()
    own = gain + spy
    tests = [
        gain_test(g, got.events, lags=5, full_events=100, error_factor=1.1)
        for g in (gain, without_exposure(gain, spy, bonds.to_numpy()), own - held)
    ]
    assert got.p_value == pytest.approx(max(g.p_value for g in tests))
    assert exp.registry.studies()["run_id"].tolist() == [ev.run_id]
    with pytest.raises(ValueError, match="has its result already"):
        exp.backtest()
    later = experiment(tmp_path, cfg)  # afterwards the config can be run again, as exploration
    later.created = datetime(2026, 12, 16, tzinfo=UTC)
    assert later.backtest(robustness=False, report=False).main_test is None


class BondApi(MockApi):
    """The mock API plus TLT, whose close goes 100, 101, ... 104, 100 and so on, with one distribution."""

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/corporate-actions" and "TLT" in req.url.params.get("symbols", ""):
            paid = {"id": "1", "symbol": "TLT", "ex_date": "2016-02-01", "rate": 2.0}
            body = {"corporate_actions": {"cash_dividends": [paid]}, "next_page_token": None}
            return httpx.Response(200, json=body)
        return super().__call__(req)

    def _bars(self, req: httpx.Request) -> dict[str, list[dict[str, Any]]]:
        out = super()._bars(req)
        asked = req.url.params
        if "TLT" in asked["symbols"].split(",") and asked["timeframe"] == "1Day":
            start, end = (pd.Timestamp(asked[k]) for k in ("start", "end"))
            out["TLT"] = []
            for i, d in enumerate(CAL.sessions(date(2016, 1, 1), date(2016, 6, 30))):
                c, at = 100.0 + i % 5, daily_timestamp(d)
                if start <= at <= end:
                    bar = {"o": c, "h": c, "l": c, "c": c, "v": 1e6, "n": 1, "vw": c}
                    out["TLT"].append({"t": at.strftime("%Y-%m-%dT%H:%M:%SZ"), **bar})
        return out


def held_by_hand(exp: runner.Experiment, bills: np.ndarray | None = None) -> np.ndarray:
    """What always holding the run's average positions earned, from its fills."""
    result = runner.run_backtest(exp.resolved, exp.inputs)
    book = result.equity.set_index(pd.Index(D[30:]))
    w, r = positions(result.fills, exp.inputs.bars, exp.inputs.actions, book["equity"], book["cash"], gap=252)
    assert w.sum(axis=1) == pytest.approx((book["long_value"] / book["equity"]).to_numpy())
    return always_holding(w, r, bills, gap=252)


@pytest.mark.parametrize("ratio", [2.0, 1.4873])  # the second leaves fractions of a share, paid in cash
def test_positions_match_the_engines_books_through_a_split_and_an_ending(
    ratio: float, tmp_path: Path
) -> None:
    """Splits of both stocks and an ended ticker: the rebuilt positions equal the engine's invested share."""
    inp = inputs()
    split = {"kind": "split", "ratio": ratio, "amount": 0.0}
    paid = {"kind": "dividend", "ratio": 0.0, "amount": 0.5}
    held = runner.run_backtest(experiment(tmp_path).resolved, inp).fills
    first = held.index[0].tz_convert(NY).date()  # split on the evening after the first purchase
    rows = [{"symbol": s, "ex_date": D[D.index(first) + 1], **split} for s in ("A", "B")]
    if ratio != 2.0:  # a second split on the same day
        rows.append({**rows[0], "ratio": 1.25})
    rows += [{"symbol": "A", "ex_date": d, **paid} for d in D[60:200:20]]
    actions = pd.DataFrame(rows).reindex(columns=list(ACTION_COLUMNS))
    inp = dataclasses.replace(inp, actions=actions, endings={"B": [Ending(D[150], 0.3)]})
    exp = experiment(tmp_path, inp=inp)
    result = runner.run_backtest(exp.resolved, inp)
    assert ("cash_in_lieu" in set(result.fills["reason"])) == (ratio != 2.0)
    book = result.equity.set_index(pd.Index(D[30:]))
    w, _ = positions(result.fills, inp.bars, actions, book["equity"], book["cash"], inp.endings, gap=252)
    assert w.sum(axis=1) == pytest.approx((book["long_value"] / book["equity"]).to_numpy(), abs=1e-9)
    assert w.max() > 0
    with pytest.raises(ValueError, match="don't match the account"):
        positions(
            result.fills,
            inp.bars,
            actions[actions["kind"] != "split"],
            book["equity"],
            book["cash"],
            inp.endings,
            gap=252,
        )


def bond_series() -> pd.Series:
    """Made-up bond returns on the test's sessions."""
    return pd.Series(np.random.default_rng(12).normal(0.0001, 0.008, len(D[30:])), index=D[30:])


def test_bond_returns_by_hand(tmp_path: Path) -> None:
    """TLT's closes 100 to 104 and a distribution of 2 on 1 February count; missing sessions are refused."""
    ctx = make_context(tmp_path, BondApi())
    days = (date(2016, 1, 4), date(2016, 3, 31))
    rules = StudyBudgetConfig()
    with pytest.raises(CacheMissError, match="TLT"):
        runner.bond_returns(ctx, rules, *days)
    service.fetch(ctx, ["TLT"], *days, Timeframe.DAY1, Feed.SIP)
    got = runner.bond_returns(ctx, rules, *days)
    raw = ctx.cache.get_bars(["TLT"], *days, Timeframe.DAY1, offline=True)["close"].to_numpy()
    assert list(got.index) == ctx.calendar.sessions(*days)
    assert got.iloc[0] == 0.0
    ex = list(got.index).index(date(2016, 2, 1))
    expected = raw[1:] / raw[:-1]
    expected[ex - 1] = raw[ex] / (raw[ex - 1] - 2.0)  # the day's return with the distribution reinvested
    assert got.iloc[1:].to_numpy() == pytest.approx(expected - 1)
    with pytest.raises(CacheMissError, match="TLT"):  # stale: the cache ends before the sample
        runner.bond_returns(ctx, rules, days[0], date(2016, 4, 29))
    ctx.close()


def test_bond_returns_need_the_distributions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Prices without the stored distributions would give a return that is too low: refused."""
    ctx = make_context(tmp_path, BondApi())
    days = (date(2016, 1, 4), date(2016, 3, 31))
    service.fetch(ctx, ["TLT"], *days, Timeframe.DAY1, Feed.SIP)
    monkeypatch.setattr(ctx.actions, "missing", lambda symbols, start, end: {"TLT": [(start, end)]})
    with pytest.raises(ValueError, match="distributions of TLT"):
        runner.bond_returns(ctx, StudyBudgetConfig(), *days)
    ctx.close()


def bill_file(tmp_path: Path, yields: pd.Series | None = None) -> str:
    """T-bill yields of 5% on every weekday, unless given."""
    if yields is None:
        days = pd.bdate_range("2022-12-01", "2024-06-28")
        yields = pd.Series(5.0, index=days)
    path = tmp_path / "bills.parquet"
    pd.DataFrame({"bill_13w": yields, "OTHER": 1.0}).to_parquet(path)
    return path.as_posix()


def test_bill_returns_by_hand(tmp_path: Path) -> None:
    """Discount yields of 3.6% on Thursday and 7.2% on Friday: Friday earns one day at Thursday's yield,
    Monday three days at Friday's. The bill cost 1 - yield x 91/360 of its value."""
    quoted = pd.Series({"2024-01-04": 3.6, "2024-01-05": 7.2, "2024-01-08": np.nan, "2024-01-09": 9.9})
    quoted.index = pd.DatetimeIndex(quoted.index)
    rules = StudyBudgetConfig(bill_yields=bill_file(tmp_path, quoted))
    got = runner.bill_returns(rules, CAL, date(2024, 1, 5), date(2024, 1, 9))
    assert list(got.index) == [date(2024, 1, 5), date(2024, 1, 8), date(2024, 1, 9)]
    friday, monday = 0.0001 / (1 - 0.0091), 0.0006 / (1 - 0.0182)
    assert got.tolist() == pytest.approx([friday, monday, monday / 3])  # Monday had no quote: Friday's
    # a later quote changes nothing before it
    quoted.iloc[-1] = 1.0
    again = runner.bill_returns(
        StudyBudgetConfig(bill_yields=bill_file(tmp_path, quoted)), CAL, date(2024, 1, 5), date(2024, 1, 9)
    )
    assert again.equals(got)
    with pytest.raises(ValueError, match="start on 2024-01-04"):
        runner.bill_returns(rules, CAL, date(2024, 1, 4), date(2024, 1, 9))
    assert len(runner.bill_returns(rules, CAL, date(2024, 1, 10), date(2024, 1, 17))) == 5
    with pytest.raises(ValueError, match=r"no T-bill yield in .* for 2024-01-18: update the file"):
        runner.bill_returns(rules, CAL, date(2024, 1, 10), date(2024, 1, 31))
    with pytest.raises(ValueError, match="needs the T-bill yields in nowhere"):
        runner.bill_returns(StudyBudgetConfig(bill_yields="nowhere"), CAL, D[0], D[9])


def cash_study(tmp_path: Path, inp: runner.RunInputs | None = None) -> runner.Experiment:
    cfg = run_config()
    main = MainTest(
        name=cfg.name, rule="r", test="gain over cash above zero", benchmark="cash", risk_premium="none",
        points=10, start=cfg.start, end=D[-1], bars=("cost_stress",), data_seen="none", capped_gain=False,
        config=Path("x.yaml"),
    )  # fmt: skip
    exp = experiment(tmp_path, cfg, inp)
    rules = StudyBudgetConfig(start=date(2026, 1, 1), bill_yields=bill_file(tmp_path))
    exp.registry.register_study("s1", main, rules, commit="abc", config_hash=config_hash(cfg), at=WHEN)
    exp.study = "s1"
    exp.bonds = bond_series()
    return exp


def test_a_main_test_against_cash(tmp_path: Path) -> None:
    """The gain is the strategy's return less bill interest on what was invested the evening before; SPY's
    Sharpe is no bar, but its beta (beyond bills) is removed."""
    exp = cash_study(tmp_path)
    ev = exp.backtest(report=False)
    got = ev.main_test
    assert got is not None
    equity = np.array([exp.resolved.portfolio.starting_cash, *ev.daily["strategy"]])
    prices = np.array([exp.resolved.portfolio.starting_cash, *ev.daily["benchmark"]])
    own, spy = equity[1:] / equity[:-1] - 1, prices[1:] / prices[:-1] - 1
    bills = runner.bill_returns(exp_rules(exp), CAL, D[30], D[-1]).to_numpy()
    book = runner.run_backtest(exp.resolved, exp.inputs).equity
    invested = (book["long_value"] / book["equity"]).to_numpy()
    assert 0 < invested.max() < 1
    gain = own - np.array([0.0, *invested[:-1]]) * bills
    tests = [
        gain_test(g, got.events, lags=5, full_events=100, error_factor=1.1)
        for g in (
            gain,
            without_exposure(gain, spy - bills, bond_series().to_numpy() - bills),
            gain + bills - held_by_hand(exp, bills),
        )
    ]
    assert got.p_value == pytest.approx(max(g.p_value for g in tests))
    check = next(c for c in ev.checks if c.name == "beats_benchmark")
    assert check.passed is None
    assert "against cash" in check.detail
    assert not any("beats_benchmark" in r or "Sharpe not above" in r for r in got.reasons)
    assert any("Main test against T-bills" in n for n in ev.notes)
    used = pd.read_parquet(Path(ev.record.artifacts_path) / "main_test_returns.parquet")
    assert (used["strategy"] - used["benchmark"]).to_numpy() == pytest.approx(gain)
    assert exp.registry.get_run(ev.run_id).metrics["bill_returns_hash"]
    assert exp.registry.get_run(ev.run_id).metrics["bond_returns_hash"]
    assert used["bonds"].tolist() == bond_series().tolist()


def exp_rules(exp: runner.Experiment) -> StudyBudgetConfig:
    registered = exp.registry.registration("s1")
    assert registered is not None
    return registered[1]


def test_bill_interest_is_no_gain_and_idle_cash_costs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bill fund held with all, half or none of the account: no gain. A fund that earns more keeps the
    difference, times its share."""
    monkeypatch.setattr(runner, "positions", lambda fills, *a, gap: (np.zeros((len(a[-1]), 0)),) * 2)
    exp = cash_study(tmp_path)
    exp._check_study()
    days = CAL.sessions(D[30], D[-1])
    bills = runner.bill_returns(exp_rules(exp), CAL, days[0], days[-1])
    spy = pd.Series(np.linspace(100, 120, len(days)), index=days)
    start = exp.resolved.portfolio.starting_cash
    for share, extra in ((0.0, 0.0), (0.5, 0.0), (1.0, 0.0), (1.0, 0.0002), (0.5, 0.0002)):
        earned = share * (bills + extra)
        earned.iloc[0] = 0.0  # bought at the first close
        equity = start * (1 + earned).cumprod()
        own, base, *_ = exp._main_returns(equity, (1 - share) * equity, spy, pd.DataFrame())
        assert (own - base).iloc[1:].to_numpy() == pytest.approx(share * extra, abs=1e-12)
        assert (own - base).iloc[0] == pytest.approx(0.0, abs=1e-15)
    # sold short for half the account: cash is 1.5 times equity, but earns interest only once
    equity = pd.Series(start, index=days)
    own, base, *_ = exp._main_returns(equity, 1.5 * equity, spy, pd.DataFrame())
    assert own.to_numpy() == pytest.approx(base.to_numpy())


@pytest.mark.parametrize("against_cash", [True, False])
def test_a_position_only_at_the_last_close_counts_as_flat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, against_cash: bool
) -> None:
    """The last close earns nothing any more, so the copy earns what idle cash does: not refused later."""
    exp = cash_study(tmp_path)
    exp._check_study()
    exp.against_cash = against_cash
    days = CAL.sessions(D[30], D[-1])
    moves = np.full((len(days), 1), 0.01)
    equity = pd.Series(exp.resolved.portfolio.starting_cash, index=days)
    for held_on, flat in ((-1, True), (-2, False)):
        weights = np.zeros((len(days), 1))
        weights[held_on] = 0.5
        monkeypatch.setattr(runner, "positions", lambda *a, w=weights, gap: (w, moves))
        exp._main_returns(equity, equity, equity, pd.DataFrame())
        assert exp.flat_overnight == flat


def test_missing_yields_stop_a_main_test_before_it_runs(tmp_path: Path) -> None:
    exp = cash_study(tmp_path)
    (tmp_path / "bills.parquet").unlink()
    with pytest.raises(ValueError, match="needs the T-bill yields"):
        exp.backtest()
    assert exp.registry.trials().empty


def test_unusable_returns_are_refused_before_the_first_trial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exp = cash_study(tmp_path)
    full = runner.Experiment._benchmark

    def gap(self: runner.Experiment, daily: pd.Series) -> tuple[object, pd.Series]:
        m, eq = full(self, daily)
        return m, eq.drop(eq.index[50])

    monkeypatch.setattr(runner.Experiment, "_benchmark", gap)
    with pytest.raises(ValueError, match="missing values"):
        exp.backtest(report=False)
    assert exp.registry.trials().empty
    assert exp.registry.runs().empty
    monkeypatch.undo()
    assert exp.backtest(report=False).main_test is not None  # the study can still run


def test_a_session_without_any_trade_keeps_its_equity(tmp_path: Path) -> None:
    """Neither symbol has a bar on one day: the main test counts it as a day without a gain."""
    inp = inputs()
    days = pd.DatetimeIndex(inp.bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    inp = dataclasses.replace(inp, bars=inp.bars[days != D[100]])
    ev = cash_study(tmp_path, inp).backtest(report=False)
    assert ev.main_test is not None
    assert D[100] not in ev.daily.index
    assert ev.main_test.sessions == len(ev.daily) + 1 == len(D[30:])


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
    assert [c.name for c in ev.checks] == ["beats_benchmark"]  # the deflated Sharpe is no check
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
    assert [c.name for c in ev.checks][:2] == ["beats_benchmark", "bootstrap_sharpe"]


def windows_experiment(tmp_path: Path, workers: int = 1) -> runner.Experiment:
    """A small walk-forward run of a universe strategy with warm-up, in `workers` processes."""
    days = sessions(date(2021, 1, 4), 400)
    cfg = run_config(
        strategy="xs_reversal",
        params={"n_long": 1},
        start=days[30],
        end=days[-1],
        warmup_sessions=20,
        sweep={"lookback_sessions": [1, 3]},
        walk_forward={"train_months": 6, "test_months": 3},
    )
    universe = pd.DataFrame({"effective_date": days[0], "symbol": ["A", "B"], "rank": [1, 2]})
    inp = dataclasses.replace(inputs(days), universe=universe)
    exp = experiment(tmp_path, cfg, inp)
    return runner.Experiment(exp.resolved, inp, exp.registry, commit="abc", now=WHEN, workers=workers)


def test_walk_forward_in_parallel_is_identical(tmp_path: Path) -> None:
    """Same registry rows in the same order, same files, same numbers with 1 process and with 2."""
    one, two = (windows_experiment(tmp_path / str(n), n) for n in (1, 2))
    a, b = one.walk_forward(report=False), two.walk_forward(report=False)
    assert len(a.fills) > 10
    assert a.windows is not None
    assert len(a.windows) > 2
    for name in ("daily", "fills", "trades", "windows"):
        pd.testing.assert_frame_equal(getattr(a, name), getattr(b, name), check_exact=True)
    pd.testing.assert_frame_equal(
        one.registry.trials().drop(columns="created_at"),
        two.registry.trials().drop(columns="created_at"),
        check_exact=True,
    )
    same = ("run_id", "config_hash", "data_hash", "fingerprint", "metrics", "checks")
    assert [getattr(a.record, f) for f in same] == [getattr(b.record, f) for f in same]


def test_a_window_task_reports_its_trials_and_errors(tmp_path: Path) -> None:
    """What a worker process does, here in this one: trials done before an error still come back."""
    exp = windows_experiment(tmp_path)
    wf = exp.cfg.walk_forward
    window = walk_forward_windows(exp.cfg.start, exp.resolved.end, wf.train_months, wf.test_months)[0]
    logged: list[tuple[str, Any, Any]] = []
    points = [{"n_long": 1, "lookback_sessions": n} for n in (1, 3)]
    run = runner.run_window(exp.resolved, exp.inputs, window, points, lambda *t: logged.append(t))
    good = runner._window_task(exp.resolved, exp.inputs, window, points)
    assert good.failure is None
    assert good.run is not None
    assert (good.trials, good.run.best, good.run.test) == (logged, run.best, run.test)
    assert [t[0] for t in logged] == ["walk_forward_train", "walk_forward_train", "walk_forward_test"]
    bad = runner._window_task(exp.resolved, exp.inputs, window, [points[0], {"n_long": 0}])
    assert bad.run is None
    assert bad.failure is not None
    assert "ValidationError" in bad.failure.trace
    assert isinstance(bad.failure.exception(), ValueError)
    assert bad.trials == logged[:1]


class AwkwardError(Exception):
    """Can be pickled but not unpickled: its arguments aren't those of `__init__`."""

    def __init__(self, one: int, two: int) -> None:
        super().__init__(f"awkward {one} {two}")


REAL_TASK = runner._window_task


def scripted_window(
    resolved: Any, inputs: Any, window: Any, points: list[dict[str, Any]], log: runner.TrialLog
) -> Any:
    """Two made-up trials for a window, then what `points` asks for in the window number `at`."""
    script, me = points[0], window
    if me == script["at"] or script["at"] is None:
        time.sleep(script.get("wait", 0))
    for i in range(2):
        log(str(me), {"i": i}, None)  # type: ignore[arg-type]
    if me == script["at"]:
        if script["mode"] == "awkward":
            raise AwkwardError(1, 2)
        if script["mode"] == "interrupt":
            raise KeyboardInterrupt
        os._exit(3)  # killed
    return me


def scripted_task(resolved: Any, inputs: Any, window: Any, points: list[dict[str, Any]]) -> Any:
    """In a worker: the real task around `scripted_window`."""
    runner.run_window = scripted_window
    return REAL_TASK(resolved, inputs, window, points)


def scripted_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: dict[str, Any], count: int, log: list[Any]
) -> tuple[list[Any], Any]:
    exp = windows_experiment(tmp_path)
    monkeypatch.setattr(runner, "_window_task", scripted_task)
    one = walk_forward_windows(exp.cfg.start, exp.resolved.end, 6, 3)[0]
    windows = [dataclasses.replace(one, test_end=one.test_end - timedelta(days=i)) for i in range(count)]
    script = {**script, "at": None if script["at"] is None else windows[script["at"]]}

    def keep(kind: str, params: Any, m: Any) -> None:
        log.append((kind, params["i"]))

    return windows, runner.windows_in_parallel(exp.resolved, exp.inputs, windows, [script], 2, keep)


def trials_of(windows: list[Any]) -> list[tuple[str, int]]:
    return [(str(w), i) for w in windows for i in range(2)]


def test_a_worker_error_that_cannot_be_sent_is_told_in_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not a broken pool: the type, the text and the worker's traceback, and no trial is lost, also not
    those of a later window that is done already."""
    log: list[Any] = []
    windows, runs = scripted_runs(tmp_path, monkeypatch, {"at": 0, "mode": "awkward", "wait": 1.5}, 2, log)
    with pytest.raises(RuntimeError, match="AwkwardError: awkward 1 2") as caught:
        list(runs)
    assert "in scripted_window" in "".join(caught.value.__notes__)
    assert log == trials_of(windows)


def test_an_interrupted_worker_keeps_its_trials(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log: list[Any] = []
    windows, runs = scripted_runs(tmp_path, monkeypatch, {"at": 1, "mode": "interrupt"}, 2, log)
    assert next(runs) == windows[0]
    with pytest.raises(KeyboardInterrupt):
        next(runs)
    assert log == trials_of(windows)


def test_a_killed_worker_loses_only_its_own_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log: list[Any] = []
    windows, runs = scripted_runs(tmp_path, monkeypatch, {"at": 0, "mode": "die", "wait": 2}, 2, log)
    with pytest.raises(BrokenProcessPool):
        list(runs)
    assert log == trials_of(windows[1:])


def test_stopping_early_cancels_the_waiting_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """As on Ctrl+C: what ran is logged once and in order, what waited does not start."""
    log: list[Any] = []
    windows, runs = scripted_runs(tmp_path, monkeypatch, {"at": None, "mode": "", "wait": 1.0}, 9, log)
    assert next(runs) == windows[0]
    runs.close()
    assert log[:2] == trials_of(windows[:1])
    assert log == [t for t in trials_of(windows) if t in log]
    assert len(log) < 2 * len(windows)


def test_a_stopped_worker_ends_after_its_current_backtest(monkeypatch: pytest.MonkeyPatch) -> None:
    stop, before = multiprocessing.get_context("spawn").Event(), signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(runner, "_STOP", [])
    monkeypatch.setattr(runner, "run_window", scripted_window)
    monkeypatch.setattr(dataclasses, "replace", lambda x, **kw: x)
    try:
        runner._start_worker(stop)
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN  # the parent decides
    finally:
        signal.signal(signal.SIGINT, before)
    script: Any = [{"at": None, "mode": ""}]
    full: Any = REAL_TASK(None, None, "w", script)  # type: ignore[arg-type]
    assert (len(full.trials), full.run, full.failure) == (2, "w", None)
    stop.set()
    cut: Any = REAL_TASK(None, None, "w", script)  # type: ignore[arg-type]
    assert (cut.trials, cut.run) == ([], None)


def test_research_workers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WF_RESEARCH_WORKERS", "4")  # only `wf run` reads it
    assert experiment(tmp_path).workers == 1
    exp = experiment(tmp_path)
    assert runner.Experiment(exp.resolved, exp.inputs, exp.registry, commit="abc", workers=3).workers == 3
    for wrong in (0, -1):
        with pytest.raises(ValueError, match="at least 1"):
            runner.research_workers(wrong)
    monkeypatch.setattr(sys, "platform", "win32")
    assert runner.research_workers(61) == 61
    with pytest.raises(ValueError, match="at most 61"):
        runner.research_workers(62)
    monkeypatch.setattr(sys, "platform", "linux")
    assert runner.research_workers(62) == 62


def test_a_child_process_never_goes_parallel(monkeypatch: pytest.MonkeyPatch) -> None:
    """A script without a `__main__` guard runs again in each worker: refused before it logs anything."""
    monkeypatch.setattr(multiprocessing, "parent_process", object)
    assert runner.research_workers(1) == 1
    with pytest.raises(ValueError, match="__main__"):
        runner.research_workers(2)


UNGUARDED = """
import multiprocessing
from pathlib import Path
from walkforward.research.runner import research_workers
research_workers(2)
with Path("logged.txt").open("a") as f:
    f.write("a trial\\n")
p = multiprocessing.get_context("spawn").Process(target=print)
p.start()
p.join()
"""


def test_a_script_without_a_guard_is_refused_in_its_workers(tmp_path: Path) -> None:
    """While a worker imports the script, `parent_process()` still says None: this needs a real one."""
    script = tmp_path / "script.py"
    script.write_text(UNGUARDED, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    done = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert "a child process can't start research workers" in done.stderr
    assert (tmp_path / "logged.txt").read_text(encoding="utf-8") == "a trial\n"  # the parent's only


UNGUARDED_LOG = """
import multiprocessing
from pathlib import Path
from walkforward.research.registry import Registry, TrialRecord
trial = TrialRecord(run_id="r", kind="backtest", name="n", strategy="s", author="a", params={}, start="", end="",
                    sharpe=None, daily_sharpe=None, total_return=None, sessions=0)
Registry(Path("r.db")).record_trial(trial)
p = multiprocessing.get_context("spawn").Process(target=print)
p.start()
p.join()
"""


def test_a_worker_that_runs_the_script_again_logs_nothing(tmp_path: Path) -> None:
    """No guard, and a trial logged before anything parallel is built: it counts once, not once a worker."""
    script = tmp_path / "script.py"
    script.write_text(UNGUARDED_LOG, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    done = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip
    assert "a worker process never writes to the registry" in done.stderr
    assert Registry(tmp_path / "r.db").trial_count() == 1


KILLED_PARENT = """
import multiprocessing, os, socket, sys, time
from concurrent.futures import ProcessPoolExecutor
from walkforward.research import runner

KEPT = []

def hello(port):
    KEPT.append(socket.create_connection(("127.0.0.1", port)))  # it closes when this process ends
    KEPT[0].sendall(f"{os.getpid():10d}".encode())
    time.sleep(1)  # so that the other worker gets the other task

if __name__ == "__main__":
    context = multiprocessing.get_context("spawn")
    pool = ProcessPoolExecutor(2, context, initializer=runner._start_worker, initargs=(context.Event(),))
    list(pool.map(hello, [int(sys.argv[1])] * 2))
    print(os.getpid(), flush=True)
    time.sleep(120)
"""


def test_idle_workers_end_when_their_parent_is_killed(tmp_path: Path) -> None:
    script = tmp_path / "script.py"
    script.write_text(KILLED_PARENT, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    kill = getattr(signal, "SIGKILL", signal.SIGTERM)  # on Windows both end a process at once
    with socket.create_server(("127.0.0.1", 0)) as server:
        server.settimeout(60)
        command = [sys.executable, str(script), str(server.getsockname()[1])]
        parent = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, text=True)
        workers = [server.accept()[0] for _ in range(2)]
        pids = [int(w.recv(10)) for w in workers]
        assert parent.stdout is not None
        os.kill(int(parent.stdout.readline()), kill)
        left = set(pids)
        try:
            for pid, worker in zip(pids, workers, strict=True):
                worker.settimeout(20)
                with contextlib.suppress(ConnectionResetError):
                    assert worker.recv(1) == b""
                left.discard(pid)
        finally:
            for pid in left:  # only this test's own workers
                os.kill(pid, kill)
            for worker in workers:
                worker.close()
            parent.kill()
            parent.communicate()


def test_a_worker_leaves_when_the_sentinel_is_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    """The thread's work in this process, with a made-up parent and exit."""
    ended: list[int] = []
    monkeypatch.setattr(multiprocessing.connection, "wait", lambda sentinels: sentinels)
    monkeypatch.setattr(os, "_exit", ended.append)
    runner._end_with(5)
    assert ended == [1]


def test_a_slice_is_kept_but_never_shared(tmp_path: Path) -> None:
    """A strategy that changes its bars changes neither the next run's nor the run's inputs."""
    inp = inputs()
    first = inp.slice(D[10], D[20])
    before = first.copy()
    assert np.shares_memory(first["close"].to_numpy(), inp.slice(D[10], D[20])["close"].to_numpy())
    first["close"] = 0.0
    first.loc[first.index[0], "open"] = -1.0
    first["new"] = 1.0
    pd.testing.assert_frame_equal(inp.slice(D[10], D[20]), before)
    days = pd.DatetimeIndex(inp.slice(D[11], D[12]).index.get_level_values("timestamp")).tz_convert(NY).date
    assert sorted(set(days)) == [D[11], D[12]]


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


def test_reproduce_uses_the_added_actions_of_the_run(tmp_path: Path) -> None:
    """A run from before the table, or from another version of it, still gives its own result."""
    ctx = cached_context(tmp_path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    held = {"strategy": "buy_hold", "params": {"symbol": "AAPL"}, "symbols": "AAPL,MSFT"}
    cfg = run_config(**held, start=date(2016, 2, 1), end=date(2016, 6, 30), warmup_sessions=5)
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    registry = Registry(sys_cfg.research.registry)
    paid = [("AAPL", date(2016, 4, 1), "dividend", 1.0, 5.0), ("SPY", date(2016, 4, 1), "dividend", 1.0, 1.0)]
    later = ("AAPL", date(2016, 7, 1), "split", 2.0, 0.0)  # after the run's end
    tables = {"none": [], "one": paid, "two": [("MSFT", date(2016, 5, 2), "dividend", 1.0, 3.0)]}

    def under(name: str) -> service.DataContext:
        added = from_records([*tables[name], later, ("ZZZ", date(2016, 4, 1), "spinoff", 1.0, 0.0)])
        return dataclasses.replace(ctx, actions=ctx.actions.replace_added(added, ctx.calendar))

    runs = {}
    for name in tables:
        inp = runner.load_inputs(under(name), resolved)
        ev = runner.Experiment(resolved, inp, registry, commit="abc").backtest(robustness=False, report=False)
        runs[name] = registry.get_run(ev.run_id)
    assert "added_actions" not in runs["none"].metrics
    assert runs["one"].metrics["added_actions"] == to_records(from_records(paid))
    assert len({r.data_hash for r in runs.values()}) == 3
    assert runs["none"].fingerprint != runs["one"].fingerprint
    for run in runs.values():
        for now in tables:
            rep = runner.reproduce(run, under(now), commit="abc")
            assert rep.identical
            assert rep.same_data


def test_reproduce_counts_a_wrong_dividend_if_the_run_did(tmp_path: Path) -> None:
    """A run from before 2026-12-25 has no mark: it gives its own result, with the doubled dividend."""
    ctx = cached_context(tmp_path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    held = {"strategy": "buy_hold", "params": {"symbol": "AAPL"}, "symbols": "AAPL,MSFT"}
    cfg = run_config(**held, start=date(2016, 2, 1), end=date(2016, 6, 30), warmup_sessions=5)
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    registry = Registry(sys_cfg.research.registry)
    twice = from_records([("AAPL", date(2016, 4, 1), "dividend", 1.0, 5.0)] * 2)
    store_actions(ctx.actions, twice.assign(id=["a", "b"], detail="cash_dividends"))
    before = dataclasses.replace(
        ctx, actions=ctx.actions.replace_added(ctx.actions.added, ctx.calendar, rule=None)
    )
    runs = {}
    for name, where in (("old", before), ("new", ctx)):
        inp = runner.load_inputs(where, resolved)
        ev = runner.Experiment(resolved, inp, registry, commit="abc").backtest(robustness=False, report=False)
        runs[name] = registry.get_run(ev.run_id)
    assert runs["new"].metrics["mislisted_dividends"] == MISLISTED_RULE
    del runs["old"].metrics["mislisted_dividends"]  # as it was then
    assert runs["old"].data_hash != runs["new"].data_hash
    assert runs["old"].metrics["total_return"] > runs["new"].metrics["total_return"]
    for run in runs.values():
        rep = runner.reproduce(run, ctx, commit="abc")
        assert rep.identical
        assert rep.same_data


def test_reproduce_uses_the_dividend_rule_that_the_run_recorded(tmp_path: Path) -> None:
    """$0.60 for each new share beside $0.15 for each old one: only the rule of 2026-12-26 leaves it out."""
    ctx = cached_context(tmp_path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    held = {"strategy": "buy_hold", "params": {"symbol": "AAPL"}, "symbols": "AAPL,MSFT"}
    cfg = run_config(**held, start=date(2016, 2, 1), end=date(2016, 6, 30), warmup_sessions=5)
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    registry = Registry(sys_cfg.research.registry)
    day = date(2016, 4, 1)
    rows = [("split", 0.25, 0.0), ("dividend", 1.0, 0.15), ("dividend", 1.0, 0.6)]
    listed = from_records([("AAPL", day, *r) for r in rows])
    store_actions(ctx.actions, listed.assign(id=["a", "b", "c"], detail=["r", "cash", "cash"]))
    runs = {}
    for rule in (None, *MISLISTED_RULES):
        where = dataclasses.replace(
            ctx, actions=ctx.actions.replace_added(ctx.actions.added, ctx.calendar, rule=rule)
        )
        inp = runner.load_inputs(where, resolved)
        ev = runner.Experiment(resolved, inp, registry, commit="abc").backtest(robustness=False, report=False)
        run = registry.get_run(ev.run_id)
        assert run.metrics.pop("mislisted_dividends") == MISLISTED_RULE
        runs[rule] = run if rule is None else dataclasses.replace(
            run, metrics=run.metrics | {"mislisted_dividends": rule}
        )  # fmt: skip
    first, newest = (runs[r] for r in MISLISTED_RULES)
    assert first.data_hash == runs[None].data_hash != newest.data_hash
    assert first.metrics["total_return"] > newest.metrics["total_return"]
    for run in runs.values():
        rep = runner.reproduce(run, ctx, commit="abc")
        assert rep.identical
        assert rep.same_data
    later = dataclasses.replace(newest, metrics=newest.metrics | {"mislisted_dividends": "2027-01-01"})
    with pytest.raises(ValueError, match="no rule '2027-01-01'"):
        runner.reproduce(later, ctx, commit="abc")


def test_reproduce_leaves_out_an_earlier_owners_rows_only_if_the_run_did(tmp_path: Path) -> None:
    plain = cached_context(tmp_path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    held = {"strategy": "buy_hold", "params": {"symbol": "AAPL"}, "symbols": "AAPL,MSFT"}
    cfg = run_config(**held, start=date(2016, 2, 1), end=date(2016, 6, 30), warmup_sessions=5)
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    registry = Registry(sys_cfg.research.registry)
    day = date(2016, 4, 1)
    listed = from_records([("AAPL", day, "dividend", 1.0, 5.0)])
    store_actions(plain.actions, listed.assign(id="a", detail="cash_dividends"))
    runs = {}
    for name in ("old", "new"):
        ctx = service.bind_universe(plain, "AAPL,MSFT")  # as `wf backtest` does
        inp = runner.load_inputs(ctx, resolved)
        ev = runner.Experiment(resolved, inp, registry, commit="abc").backtest(robustness=False, report=False)
        runs[name] = registry.get_run(ev.run_id)
        folder = tmp_path / "universe" / "us_broad"
        folder.mkdir(parents=True, exist_ok=True)
        fix = pd.DataFrame([("a", "AAPL", day, "dividend", "drop")], columns=list(FIX_COLUMNS))
        fix.to_parquet(folder / "action_fixes.parquet")
    assert "action_fixes" not in runs["old"].metrics
    assert runs["new"].metrics["action_fixes"] is True
    assert runs["old"].data_hash != runs["new"].data_hash
    assert runs["old"].metrics["total_return"] > runs["new"].metrics["total_return"]
    for run in runs.values():
        for ctx in (plain, service.bind_universe(plain, "AAPL,MSFT")):
            rep = runner.reproduce(run, ctx, commit="abc")
            assert rep.identical
            assert rep.same_data


def test_reproduce_finds_a_run_from_before_cash_in_lieu(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old engine kept the fraction that a split leaves; the new one pays it in cash."""
    ctx = cached_context(tmp_path)
    split = from_records([("AAPL", date(2016, 4, 1), "split", 1.4873, 0.0)])
    ctx = dataclasses.replace(ctx, actions=ctx.actions.replace_added(split, ctx.calendar))
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    held = {"strategy": "buy_hold", "params": {"symbol": "AAPL"}, "symbols": "AAPL,MSFT"}
    cfg = run_config(**held, start=date(2016, 2, 1), end=date(2016, 6, 30), warmup_sessions=5)
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    registry = Registry(sys_cfg.research.registry)
    exp = runner.Experiment(resolved, runner.load_inputs(ctx, resolved), registry, commit="old")
    with monkeypatch.context() as m:
        m.setattr(Backtest, "_pay_fraction", lambda *a: None)
        old = registry.get_run(exp.backtest(robustness=False, report=False).record.run_id)
    rep = runner.reproduce(old, ctx, commit="new")
    assert not rep.identical
    assert rep.same_data
    assert rep.cash_in_lieu
    assert not rep.no_stored_fills
    changed = runner.reproduce(dataclasses.replace(old, data_hash="other"), ctx, commit="new")
    assert not changed.cash_in_lieu  # the data may be the reason
    assert not changed.no_stored_fills
    windows = dataclasses.replace(old, artifacts_path=old.artifacts_path.replace("/", "\\"))
    assert runner.reproduce(windows, ctx, commit="new").cash_in_lieu

    path = Path(old.artifacts_path) / "fills.parquet"
    stored = pd.read_parquet(path)
    stored.assign(quantity=stored["quantity"] + 1).to_parquet(path)
    assert not runner.reproduce(old, ctx, commit="new").cash_in_lieu  # they differ before that
    stored.assign(reason="cash_in_lieu").to_parquet(path)
    assert not runner.reproduce(old, ctx, commit="new").cash_in_lieu  # the run had it too
    path.unlink()
    rep = runner.reproduce(old, ctx, commit="new")  # nothing to compare with
    assert (rep.cash_in_lieu, rep.no_stored_fills) == (False, True)


def write_endings(root: Path, rows: list[tuple[str, date, float]]) -> None:
    folder = root / "universe" / "us_broad"
    folder.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame(rows, columns=["symbol", "last_session", "loss"]).assign(cause="calm")
    table.to_parquet(folder / "endings.parquet")


def test_runs_outside_a_band_settle_dead_tickers_and_old_ones_reproduce(tmp_path: Path) -> None:
    ctx = cached_context(tmp_path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    held = {"strategy": "buy_hold", "params": {"symbol": "AAPL"}, "symbols": "AAPL,MSFT"}
    cfg = run_config(**held, start=date(2016, 2, 1), end=date(2016, 6, 30))
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    registry = Registry(sys_cfg.research.registry)

    def record() -> RunRecord:
        inp = runner.load_inputs(ctx, resolved)
        ev = runner.Experiment(resolved, inp, registry, commit="abc").backtest(robustness=False, report=False)
        return registry.get_run(ev.run_id)

    old = record()  # as every run before the top-100 list had endings
    assert "endings" not in old.metrics
    # nothing of ours ended (MSFT later than the run): not even the data hash changes
    write_endings(tmp_path, [("OTHER", date(2016, 3, 1), 0.3), ("MSFT", date(2016, 7, 1), 0.3)])
    assert runner.load_inputs(ctx, resolved).data_hash == old.data_hash
    write_endings(tmp_path, [("AAPL", date(2016, 4, 29), 0.3)])
    inp = runner.load_inputs(ctx, resolved)
    assert inp.endings == {"AAPL": [Ending(date(2016, 4, 29), 0.3)]}
    assert runner.load_inputs(ctx, resolved, endings=False).data_hash == old.data_hash
    new = record()
    assert new.metrics["endings"] is True
    assert new.data_hash != old.data_hash
    assert new.fingerprint != old.fingerprint
    for run, left_out in ((old, True), (new, False)):
        rep = runner.reproduce(run, ctx, commit="abc")
        assert rep.identical
        assert rep.same_data
        assert rep.endings_left_out is left_out


def test_a_position_stuck_without_trades_is_a_note_of_the_run(tmp_path: Path) -> None:
    inp = inputs()
    days = pd.DatetimeIndex(inp.bars.index.get_level_values("timestamp")).tz_convert("America/New_York").date
    dead = (inp.bars.index.get_level_values("symbol") == "A") & (days > D[60])
    inp = dataclasses.replace(inp, bars=inp.bars[~dead])
    cfg = run_config(strategy="buy_hold", params={"symbol": "A"})
    ev = experiment(tmp_path, cfg, inp).backtest(robustness=False, report=False)
    (note,) = [n for n in ev.notes if STALE_NOTE in n]
    assert f"A {STALE_NOTE} since {D[60]}" in note
    assert f"warning: {note}" in summary_text(ev)
    walk_cfg = run_config(
        strategy="buy_hold", params={"symbol": "A"}, start=D[0], end=D[140],
        walk_forward={"train_months": 1, "test_months": 6},
    )  # fmt: skip
    ev = experiment(tmp_path, walk_cfg, inp).walk_forward(report=False)
    assert [n for n in ev.notes if STALE_NOTE in n] == [note]


def test_the_warning_setting_is_not_part_of_the_config_hash(tmp_path: Path) -> None:
    """It changes no result, and configs from before it must keep their hashes."""
    a = runner.resolve(run_config(), system(tmp_path), TODAY)
    research = a.research.model_copy(update={"stale_after_sessions": 3})
    assert a.model_copy(update={"research": research}).hash == a.hash
    dump = a.model_dump(mode="json")
    del dump["research"]["stale_after_sessions"]
    assert runner.ResolvedRun.model_validate(dump).research.stale_after_sessions == 10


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
        mode="json",
        exclude={"research": {"registry", "runs_dir", "reports_dir", "stale_after_sessions"}, "events": True},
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


# ---------------------------------------------------------------- earnings-morning event runs
def earnings_store(tmp_path: Path, filings: list[tuple[str, str, str]]) -> Path:
    """A store of (ticker, acceptance time ET, form) and the config that names it."""
    mapper = SessionMapper(CAL)
    rows = []
    for i, (ticker, when, form) in enumerate(filings):
        at = pd.Timestamp(when, tz=NY).tz_convert("UTC")
        rows.append(
            {"cik": f"{ord(ticker):010d}", "accession": f"{ticker}-{i}", "form": form,
             "filing_date": at.tz_convert(NY).date(), "report_date": None, "acceptance_at": at,
             "acceptance_time_known": True, "available_at": at, "items": "2.02", "item_basis": "items",
             "tradable_session": mapper.tradable_session(at), "timing": mapper.timing(at),
             "first_seen_at": at}
        )  # fmt: skip
    store = EarningsStore(tmp_path / "earnings")
    store.write_filings(pd.DataFrame(rows))
    names = {"valid_from": None, "valid_to": None, "source": "test", "resolved_at": "2027-01-01T00:00:00Z"}
    tickers = sorted({t for t, _, _ in filings})
    store.write_tickers(
        pd.DataFrame(
            [{"ticker": t, "cik": f"{ord(t):010d}", "name": t, **names} for t in tickers],
            columns=list(TICKER_COLUMNS),
        )
    )
    config = tmp_path / "earnings.yaml"
    config.write_text(f"store_dir: {store.root.as_posix()}\n", encoding="utf-8")
    return config


def test_earnings_filter_keeps_the_first_session_after_the_filing(tmp_path: Path) -> None:
    system = event_system(tmp_path)
    write_scan(system)  # candidates on EVENT_DAYS[1] (A, B) and EVENT_DAYS[4] (C)
    config = earnings_store(
        tmp_path,
        [
            ("A", f"{EVENT_DAYS[0]} 16:30", "8-K"),  # the evening before: known at the open
            ("B", f"{EVENT_DAYS[1]} 10:30", "8-K"),  # during the session: not known at the open
            ("C", f"{EVENT_DAYS[4]} 07:00", "8-K/A"),  # an amendment
        ],
    )
    today = date(2027, 12, 31)
    plain = runner.resolve(event_config(), system, today)
    only = runner.resolve(event_config(earnings_config=str(config)), system, today)
    every = runner.event_candidates(plain, EVENT_DAYS[0], EVENT_DAYS[-1])
    assert [s for s, _ in every.index] == ["A", "B", "C"]
    kept = runner.event_candidates(only, EVENT_DAYS[0], EVENT_DAYS[-1])
    assert list(kept.index) == [("A", EVENT_DAYS[1])]
    assert "earnings_config" not in plain.model_dump()["run"]["events"]  # old event runs keep their hashes
    assert only.hash != plain.hash


def gap_up_morning(symbol: str) -> pd.DataFrame:
    """One session: a flat opening range at 105, a breakout at 09:46, then flat at 106."""
    starts = CAL.bar_starts(EVENT_DAYS[1], Timeframe.MIN1)
    price = np.where(np.arange(len(starts)) < 16, 105.0, 106.0)
    index = pd.MultiIndex.from_arrays([starts, [symbol] * len(starts)], names=["timestamp", "symbol"])
    return pd.DataFrame(
        {"open": price, "high": price, "low": price, "close": price, "volume": 1e5, "vwap": price,
         "trade_count": 10.0, ADJ_FACTOR: 1.0, "prev_close": 100.0, "rvol_base": 5e5,
         "market_volume": 4e6},
        index=index,
    )  # fmt: skip


def test_aggressive_configs_spend_only_the_settled_cash(tmp_path: Path) -> None:
    for name, multiplier in (("earnings_gap_go", 1.0), ("earnings_gap_go_2x", 2.0)):
        cfg = load_run_config(REPO_ROOT / "configs/strategies/intraday_costs" / f"{name}.yaml")
        table = str(REPO_ROOT / "configs/costs/us_stocks_intraday.yaml")
        cfg = cfg.model_copy(
            update={
                "costs": {**cfg.costs, "tiers_file": table},
                "start": EVENT_DAYS[0],
                "end": EVENT_DAYS[-1],
            }
        )
        resolved = runner.resolve(cfg, event_system(tmp_path), date(2030, 1, 1))
        runner.check_event_bounds(resolved)
        symbols = ["A", "B", "C"]
        bars = pd.concat([gap_up_morning(s) for s in symbols]).sort_index()
        known = np.array([EVENT_DAYS[0].toordinal()])
        inp = inputs(EVENT_DAYS)
        inp = runner.RunInputs(
            bars=bars, actions=inp.actions, benchmark_bars=inp.benchmark_bars,
            benchmark_actions=inp.benchmark_actions, benchmark_adjusted=inp.benchmark_adjusted,
            calendar=CAL, data_hash="x", symbols=tuple(symbols),
            dollar_volume=DollarVolume(dict.fromkeys(symbols, known), dict.fromkeys(symbols, np.array([1e9]))),
        )  # fmt: skip
        fills = runner.run_backtest(resolved, inp).fills
        buys, sells = fills[fills["side"] == "buy"], fills[fills["side"] == "sell"]
        assert len(buys) == 2  # the third name finds the day's cash spent
        assert (buys["quantity"] % 1 != 0).all()  # fractional shares
        assert float((buys["quantity"] * buys["price"]).sum()) <= 1000.0
        assert buys["quantity"].sum() == pytest.approx(sells["quantity"].sum())  # flat by the close
        assert resolved.costs.tiered is not None
        early = resolved.costs.tiered.time_of_day
        assert early is not None
        column = resolved.costs.tiered.price_floors.index(50)
        half = early[1].half_spread_bps[0][column] * multiplier  # 09:46, $100M+ a day, $50 and up
        paid = float(buys["price"].iloc[0]) / 106.0 - 1
        assert paid * 1e4 == pytest.approx(half, abs=0.1 * multiplier)  # the rest is impact


# ---------------------------------------------------------------- costs by liquidity and price
def tiers_file(tmp_path: Path, spreads: tuple[float, float] = (10.0, 10.0)) -> Path:
    path = tmp_path / "tiers.yaml"
    path.write_text(
        json.dumps(  # JSON is YAML
            {
                "price_floors": [0],
                "tiers": [
                    {"min_dollar_volume": 1e6, "half_spread_bps": [spreads[0]], "impact_bps": 0},
                    {"min_dollar_volume": 0, "half_spread_bps": [spreads[1]], "impact_bps": 0},
                ],
                "lookback_sessions": 3,
                "open_spread_multiplier": 1.0,
                "open_impact_multiplier": 1.0,
            }
        ),
        encoding="utf-8",
    )
    return path


CHEAP: dict[str, object] = {"half_spread_bps": 0.5}


@pytest.mark.parametrize("kind", ["backtest", "walk_forward"])
def test_a_run_below_the_cost_rules_is_refused_before_it_is_seen(tmp_path: Path, kind: str) -> None:
    exp = experiment(tmp_path, run_config(costs=CHEAP))
    with pytest.raises(ValueError, match=r"half_spread_bps 0\.5 below 4.*approved_lower"):
        getattr(exp, kind)(report=False)
    assert exp.registry.runs().empty
    assert exp.registry.trials().empty


def test_an_experiment_is_measured_by_the_system_costs(tmp_path: Path) -> None:
    """Also when a script builds it: an approved cost by symbol may be repeated, not undercut."""
    base = system(tmp_path)
    costs = base.costs.model_copy(update={"half_spread_by_symbol": {"A": 1.0, "B": 7.0}})
    approved = base.model_copy(update={"costs": costs})

    def run(own: dict[str, object], resolved_costs: dict[str, float] | None = None) -> str:
        resolved = runner.resolve(run_config(costs=own), approved, TODAY)
        if resolved_costs is not None:
            changed = resolved.costs.model_copy(update={"half_spread_by_symbol": resolved_costs})
            resolved = resolved.model_copy(update={"costs": changed})
        registry = Registry(tmp_path / "r.db")
        return runner.Experiment(resolved, inputs(), registry, commit="abc", base_costs=costs).low_costs.what

    assert run({}) == ""
    assert run({"half_spread_by_symbol": {"A": 1.0, "B": 7.0}}) == ""
    assert "B 4 below 7" in run({"half_spread_by_symbol": {"A": 1.0}})
    assert "A 0 below 1" in run({}, {"A": 0.0, "B": 7.0})
    assert "A 0.5 below 1" in run({}, {"A": 0.5, "B": 7.0})
    assert "B 4 below 7" in run({}, {})


def old_run(tmp_path: Path, kind: str, monkeypatch: pytest.MonkeyPatch) -> RunRecord:
    """A run below today's cost rules, stored before they existed."""
    wf = {"train_months": 3, "test_months": 1}
    with monkeypatch.context() as before:
        before.setattr(runner, "stored_low_costs", lambda *a, **k: NO_LOW_COSTS)
        exp = experiment(tmp_path, run_config(costs=CHEAP, walk_forward=wf))
        ev = exp.backtest(robustness=False) if kind == "backtest" else exp.walk_forward()
    return ev.record


@pytest.mark.parametrize("kind", ["backtest", "walk_forward"])
def test_an_old_run_below_the_cost_rules_still_reproduces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    stored = old_run(tmp_path, kind, monkeypatch)
    monkeypatch.setattr(runner, "load_inputs", lambda *a, **k: inputs())
    actions = SimpleNamespace(replace_added=lambda *a, **k: None)
    monkeypatch.setattr(runner, "replace", lambda ctx, **k: ctx)
    monkeypatch.setattr(runner, "_ended", lambda *a: [])
    ctx = SimpleNamespace(actions=actions, calendar=CAL, universe=None)
    assert runner.reproduce(stored, ctx, commit="abc").identical  # type: ignore[arg-type]


def test_approved_low_costs_are_named_in_the_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    low = LowCosts("half_spread_bps 0.5 below 4", "measured, see journal")
    monkeypatch.setattr(runner, "stored_low_costs", lambda *a, **k: low)
    ev = experiment(tmp_path, run_config(costs=CHEAP)).backtest(robustness=False)
    [note] = [n for n in ev.notes if "half_spread_bps" in n]
    assert note == "Costs below the rules, approved: half_spread_bps 0.5 below 4 (measured, see journal)"
    assert f"warning: {note}" in summary_text(ev)
    assert "half_spread_bps 0.5 below 4" in Path(ev.record.report_path).read_text(encoding="utf-8")


def test_tiered_costs_load_volumes_price_fills_and_reproduce(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("walkforward.config.COST_TABLES", tmp_path)  # where this test's table lies
    ctx = cached_context(tmp_path)
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    dates = {"start": date(2016, 2, 1), "end": date(2016, 6, 30), "warmup_sessions": 5}
    dates |= {"strategy": "buy_hold", "params": {"symbol": "AAPL"}}
    flat = runner.resolve(run_config(symbols="AAPL,MSFT", **dates), sys_cfg, TODAY)
    costs = {"tiers_file": str(tiers_file(tmp_path))}
    resolved = runner.resolve(run_config(symbols="AAPL,MSFT", costs=costs, **dates), sys_cfg, TODAY)
    assert resolved.costs.tiered is not None
    assert resolved.hash != flat.hash
    inp, plain = runner.load_inputs(ctx, resolved), runner.load_inputs(ctx, flat)
    assert plain.dollar_volume is None
    assert inp.data_hash != plain.data_hash
    assert inp.dollar_volume is not None
    assert set(inp.dollar_volume.days) == {"AAPL", "MSFT", "SPY"}  # the benchmark pays them too
    first = pd.DatetimeIndex(inp.bars.index.get_level_values("timestamp")).tz_convert("America/New_York")[0]
    assert inp.dollar_volume.before("AAPL", first.date()) > 0  # history before the first loaded bar
    registry = Registry(sys_cfg.research.registry)
    ev = runner.Experiment(resolved, inp, registry, commit="abc").backtest(report=False)
    f = ev.fills
    assert len(f) > 0
    assert (abs(f["price"] / f["reference_price"] - 1) * 1e4).to_numpy() == pytest.approx(10.0)
    # the table is stored with the run: a later change to its file doesn't change the reproduction
    tiers_file(tmp_path, (99.0, 99.0))
    rep = runner.reproduce(registry.get_run(ev.run_id), ctx, commit="abc")
    assert rep.identical
    assert rep.same_data


def test_random_entries_pay_the_tiered_cost_of_the_real_trades(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("walkforward.config.COST_TABLES", tmp_path)
    seen: list[float] = []
    real = robustness.random_entry_benchmark

    def spy(*a: object, round_trip_cost: float, **k: object) -> object:
        seen.append(round_trip_cost)
        return real(*a, round_trip_cost=round_trip_cost, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(runner, "random_entry_benchmark", spy)
    inp = inputs()
    inp.dollar_volume = DollarVolume({}, {})  # nothing known: every fill pays the last tier's 50 bps
    cfg = run_config(costs={"tiers_file": str(tiers_file(tmp_path, (10.0, 50.0)))})
    experiment(tmp_path, cfg, inp).backtest(report=False)
    experiment(tmp_path).backtest(report=False)
    assert seen[0] == pytest.approx(0.0100, rel=0.05)  # 2 x 50 bps, of the entry value
    assert seen[1] == pytest.approx(0.0008)  # the flat model: unchanged


def test_band_runs_settle_dead_tickers_and_reproduce(tmp_path: Path) -> None:
    ctx = cached_context(tmp_path)
    folder = tmp_path / "universe" / "us_broad"
    folder.mkdir(parents=True)
    members = {"effective_date": [date(2016, 2, 1)] * 2, "decision_date": [date(2016, 1, 29)] * 2}
    pd.DataFrame(
        {**members, "rank": [1, 2], "symbol": ["AAPL", "MSFT"], "dollar_volume": 1e9, "close": 50.0}
    ).to_parquet(folder / "large.parquet")
    empty_actions().to_parquet(folder / "inherited_actions.parquet")
    pd.DataFrame(columns=list(FIX_COLUMNS)).to_parquet(folder / "action_fixes.parquet")

    def write(loss: float) -> None:
        pd.DataFrame(
            {
                "symbol": ["AAPL", "MSFT", "OTHER"],
                "last_session": [date(2016, 4, 29), date(2016, 7, 1), date(2016, 3, 1)],
                "cause": "unexplained",
                "loss": loss,
            }
        ).to_parquet(folder / "endings.parquet")

    write(0.5)
    band = service.bind_universe(ctx, "us_broad:large")
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    cfg = run_config(
        strategy="buy_hold",
        params={"symbol": "AAPL"},
        symbols="us_broad:large",
        start=date(2016, 2, 1),
        end=date(2016, 6, 30),
    )
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    inp = runner.load_inputs(band, resolved)
    assert inp.endings == {"AAPL": [Ending(date(2016, 4, 29), 0.5)]}  # MSFT ends after the run
    registry = Registry(sys_cfg.research.registry)
    ev = runner.Experiment(resolved, inp, registry, commit="abc").backtest(robustness=False, report=False)
    dead = ev.fills[ev.fills["reason"] == ExitReason.DELISTED.value]
    assert len(dead) == 1
    aapl = inp.bars["close"].xs("AAPL", level="symbol")
    last = aapl[aapl.index < pd.Timestamp("2016-04-30", tz="America/New_York")].iloc[-1]
    assert dead["price"].iloc[0] == pytest.approx(0.5 * last)
    assert runner.reproduce(registry.get_run(ev.run_id), band, commit="abc").identical
    write(0.0)
    assert runner.load_inputs(band, resolved).data_hash != inp.data_hash


# ---------------------------------------------------------------- holds of weeks to months (SPEC 4)
HOLD = {"max_holding_days": 20}


def holding(monkeypatch: pytest.MonkeyPatch) -> None:
    """The run's strategy becomes: hold 100 A and 50 B all the time; the holding limit sells them."""
    from tests.engine.conftest import Scripted
    from walkforward.engine.orders import Order, Side

    def hold(ctx: Context, data: object) -> list[Order]:
        want = {"A": 100, "B": 50}
        return [Order(s, Side.BUY, n) for s, n in want.items() if not ctx.position(s)]

    monkeypatch.setattr(runner, "build_strategy", lambda *a: Scripted(hold))


def long_inputs(*rows: tuple[object, ...]) -> runner.RunInputs:
    return dataclasses.replace(
        inputs(), endings={}, actions=pd.DataFrame(list(rows), columns=list(ACTION_COLUMNS))
    )


def test_a_long_hold_is_checked_before_anything_is_loaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sys_cfg = system(tmp_path)
    resolved = runner.resolve(run_config(long_hold=HOLD), sys_cfg, TODAY)
    assert resolved.portfolio.max_holding_days == 5  # what everything but the engine reads
    assert resolved.limits.max_holding_days == 20
    assert runner.ResolvedRun.model_validate(resolved.model_dump(mode="json")) == resolved
    plain = runner.resolve(run_config(), sys_cfg, TODAY)
    assert plain.limits is plain.portfolio
    assert plain.hash != resolved.hash
    with pytest.raises(ValueError, match="long_hold 127 is above the 126 sessions"):
        runner.resolve(run_config(long_hold={"max_holding_days": 127}), sys_cfg, TODAY)
    # D[30] to D[-1] are 270 sessions: ten rounds of 27, not of 28
    runner.resolve(run_config(long_hold={"max_holding_days": 27}), sys_cfg, TODAY)
    with pytest.raises(ValueError, match="270 sessions are too few for holds of 28: at least 280"):
        runner.resolve(run_config(long_hold={"max_holding_days": 28}), sys_cfg, TODAY)
    with pytest.raises(ValueError, match="a run on the holdout can't take a long_hold"):
        runner.resolve(run_config(long_hold=HOLD), sys_cfg, TODAY, include_holdout=True)
    monkeypatch.setattr(runner, "LONG_HOLDS", tmp_path / "gone.yaml")
    runner.resolve(run_config(), sys_cfg, TODAY)  # no other run reads the file
    with pytest.raises(ValueError, match="a long_hold needs"):
        runner.resolve(run_config(long_hold=HOLD), sys_cfg, TODAY)


def test_a_long_run_by_hand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    holding(monkeypatch)
    paid = ("d", "A", D[40], "dividend", 1.0, 0.25, "")
    ev = experiment(tmp_path, run_config(long_hold=HOLD), long_inputs(paid)).backtest(report=False)
    first = ev.trades[ev.trades["symbol"] == "A"].iloc[0]
    assert (first["entry_session"], first["exit_session"]) == (D[31], D[51])  # 20 sessions later
    assert ev.metrics.dividends == pytest.approx(100 * 0.25)
    checks = {c.name: c for c in ev.checks}
    # the default cost is 4 bps of the traded value; at 2x the sale of what is left costs 8
    value = sum(
        n * float(inputs().bars.xs(s, level="symbol")["close"].iloc[-1]) for s, n in (("A", 100), ("B", 50))
    )
    assert ev.stress is not None
    held = ev.metrics.open_positions
    assert held == 2
    assert checks["cost_stress"].value == pytest.approx(ev.stress.net_pnl - value * 0.0008, rel=1e-3)
    assert "still open" in checks["cost_stress"].detail
    assert checks["random_entry"].passed is None
    assert ev.random_entry is None
    assert ev.bootstrap is not None
    assert ev.bootstrap.block == 20
    notes = [n for n in ev.notes if n.startswith(runner.LONG_HOLD_NOTE)]
    assert len(notes) == 4
    assert "up to 20 sessions, research only" in notes[0]
    assert "Idle cash earns no interest and taxes aren't counted." in notes[0]
    assert "2 still open at the end" in notes[1]
    assert "$25 of dividends" in notes[2]
    assert "SPY's in the comparison are reinvested" in notes[2]
    assert "bootstrap_sharpe says little, with only 14 blocks of 20 sessions" in notes[3]  # 270 sessions
    assert all(n in summary_text(ev) for n in notes)


def test_enough_blocks_need_no_note(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    holding(monkeypatch)
    limits = tmp_path / "limits.yaml"
    limits.write_text("{max_holding_days: 20, min_rounds: 10, note_below_blocks: 13}", encoding="utf-8")
    monkeypatch.setattr(runner, "LONG_HOLDS", limits)
    ev = experiment(tmp_path, run_config(long_hold=HOLD), long_inputs()).backtest(report=False)  # 13.5 blocks
    assert not any("says little" in n for n in ev.notes)


def test_a_normal_run_keeps_its_checks_and_notes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    holding(monkeypatch)
    ev = experiment(tmp_path, run_config(), long_inputs()).backtest(report=False)
    assert {c.name: c for c in ev.checks}["cost_stress"].value == ev.stress.net_pnl  # type: ignore[union-attr]
    assert ev.random_entry is not None
    assert ev.bootstrap is not None
    assert ev.bootstrap.block == 5
    assert not [n for n in ev.notes if n.startswith(runner.LONG_HOLD_NOTE)]


def test_a_long_run_refuses_what_would_be_wrong(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    holding(monkeypatch)
    cfg = run_config(long_hold=HOLD)
    spin = ("s", "B", D[60], "spinoff", 1.0, 0.0, "spin_offs new=C rate=1/4")
    exp = experiment(tmp_path, cfg, long_inputs(spin))
    with pytest.raises(ValueError, match=f"{D[60]} B spin-off"):
        exp.backtest(report=False)
    with pytest.raises(ValueError, match="a walk-forward run can't take a long_hold"):
        exp.walk_forward(report=False)
    exp.study = "some-study"
    with pytest.raises(ValueError, match="a main test can't take a long_hold"):
        exp.backtest(report=False)
    with pytest.raises(ValueError, match="needs the endings table"):
        experiment(tmp_path, cfg, inputs()).backtest(report=False)
    assert exp.registry.trial_count() == 0
    assert exp.registry.runs().empty


def test_a_dead_stock_in_a_long_run_is_settled_and_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    holding(monkeypatch)
    inp = long_inputs()
    of_bar = pd.DatetimeIndex(inp.bars.index.get_level_values("timestamp")).tz_convert(NY).date
    dead = (inp.bars.index.get_level_values("symbol") == "A") & (of_bar > D[60])
    inp = dataclasses.replace(inp, bars=inp.bars[~dead], endings={"A": [Ending(D[60], 0.3)]})
    ev = experiment(tmp_path, run_config(long_hold=HOLD), inp).backtest(report=False)
    assert any("1 ended early" in n for n in ev.notes)
    settled = ev.fills[ev.fills["reason"] == "delisted"]
    assert len(settled) == 1
    # settling is free, so it must not dilute the cost rate
    result = runner.run_backtest(runner.resolve(run_config(long_hold=HOLD), system(tmp_path), TODAY), inp)
    assert runner.unsold_cost(result) == pytest.approx(result.portfolio.gross_exposure() * 0.0004, rel=1e-3)


def test_without_trades_nothing_is_left_to_sell(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.engine.conftest import Scripted

    monkeypatch.setattr(runner, "build_strategy", lambda *a: Scripted(lambda c, d: None))
    ev = experiment(tmp_path, run_config(long_hold=HOLD), long_inputs()).backtest(report=False)
    assert {c.name: c for c in ev.checks}["cost_stress"].value == 0


def test_a_long_run_reproduces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Also after the limit in configs/ was lowered: a stored run stays what it was."""
    from tests.engine.conftest import Scripted
    from walkforward.engine.orders import Order, Side

    def hold(ctx: Context, data: object) -> list[Order] | None:
        return None if ctx.position("AAPL") else [Order("AAPL", Side.BUY, 10)]

    monkeypatch.setattr(runner, "build_strategy", lambda *a: Scripted(hold))
    ctx = cached_context(tmp_path)
    write_endings(tmp_path, [("OTHER", date(2016, 3, 1), 0.3)])
    sys_cfg = config_for(tmp_path).model_copy(update={"research": system(tmp_path).research})
    cfg = run_config(
        symbols="AAPL,MSFT", start=date(2016, 2, 1), end=date(2016, 6, 30), long_hold={"max_holding_days": 10}
    )
    resolved = runner.resolve(cfg, sys_cfg, TODAY)
    registry = Registry(sys_cfg.research.registry)
    exp = runner.Experiment(resolved, runner.load_inputs(ctx, resolved), registry, commit="abc")
    ev = exp.backtest(robustness=False, report=False)
    assert "forced_holding_limit" in set(ev.fills["reason"])
    monkeypatch.setattr(runner, "LONG_HOLDS", tmp_path / "gone.yaml")
    assert runner.reproduce(registry.get_run(ev.run_id), ctx, commit="abc").identical
