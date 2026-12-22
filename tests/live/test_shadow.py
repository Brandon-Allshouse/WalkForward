"""Shadow replay, paper-vs-simulated tracking and the parity check."""

from __future__ import annotations

import dataclasses
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.data.mock_api import MockApi, make_context
from tests.live.conftest import CAL, daily_frame
from walkforward.config import RunConfig
from walkforward.data.bars import Feed, Timeframe
from walkforward.engine.backtest import Backtest
from walkforward.engine.orders import Side
from walkforward.live.oms import FillRecord
from walkforward.live.shadow import (
    ShadowSummary,
    Tracking,
    check_parity,
    compare,
    daily_equity,
    historical_features,
    replay,
    save_result,
    summarize,
)
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.buy_hold import BuyAndHold, BuyAndHoldParams

LATE = datetime(2016, 7, 1, 12, tzinfo=UTC)


def buy_hold_run(**kw: object) -> RunConfig:
    return RunConfig.model_validate(
        {
            "name": "bh",
            "strategy": "buy_hold",
            "params": {"weight": 0.5},
            "symbols": "SPY",
            "start": date(2016, 3, 1),
            **kw,
        }
    )


@pytest.fixture
def ctx(tmp_path: Path):  # type: ignore[no-untyped-def]
    context = make_context(tmp_path, MockApi(), now=lambda: LATE)
    context.cache.get_bars(["SPY", "QQQ"], date(2016, 1, 4), date(2016, 6, 30), Timeframe.DAY1, feed=Feed.SIP)
    context.actions.ensure(["SPY", "QQQ"], date(2016, 1, 4), date(2016, 6, 30))
    yield context
    context.close()


def test_replay_refuses_a_research_only_hold(ctx) -> None:  # type: ignore[no-untyped-def]
    run = buy_hold_run(portfolio={"max_holding_days": 7})
    with pytest.raises(ValueError, match="research only"):
        replay(ctx, ctx.config, run, Feed.SIP, date(2016, 6, 1), date(2016, 6, 30))


def test_replay_and_summary(ctx, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    result = replay(
        ctx, ctx.config, buy_hold_run(), Feed.SIP, date(2016, 6, 1), date(2016, 6, 30), starting_cash=50_000
    )
    eq = daily_equity(result)
    assert eq.index[0] == date(2016, 6, 1)
    assert eq.index[-1] == date(2016, 6, 30)
    assert result.portfolio.starting_cash == 50_000
    assert len(result.fills) == 1  # one buy, held
    s = summarize("bh", result)
    assert s.sessions == len(eq)
    assert s.day_pnl == pytest.approx(0.0)  # flat prices
    assert "bh (shadow)" in s.line()
    save_result(tmp_path / "out", result)
    assert (tmp_path / "out" / "equity.csv").read_text().startswith("session,equity")
    assert ShadowSummary("x", 1, 1.0, None, 0.0, 0).line().startswith("x (shadow): equity 1, total")


def test_historical_features_and_parity(ctx) -> None:  # type: ignore[no-untyped-def]
    run = RunConfig.model_validate(
        {"name": "rsi", "strategy": "rsi2", "params": {"trend_sma": 5, "exit_sma": 0}, "symbols": "SPY,QQQ",
         "start": date(2016, 5, 2)}
    )  # fmt: skip
    hist = historical_features(ctx, ctx.config, run, Feed.SIP, date(2016, 5, 2), date(2016, 6, 30))
    assert {"close", "rsi"} <= set(hist.columns)
    last = hist.index.get_level_values("timestamp").max()
    live = hist.xs(last, level="timestamp", drop_level=False).reset_index()
    fields = ["timestamp", "symbol", "close", "rsi"]
    assert check_parity(live[fields], hist, 1e-9).ok
    bad = live[fields].copy()
    bad["close"] = bad["close"] + [0.01] + [0.0] * (len(bad) - 1)
    result = check_parity(bad, hist, 1e-9)
    assert not result.ok
    assert "close: live" in result.line()
    assert result.compared == 4


def test_parity_missing_rows_and_empty() -> None:
    days = CAL.sessions(date(2027, 1, 4), date(2027, 1, 6))
    hist = daily_frame({"A": [1.0, 2.0, 3.0], "B": [1.0, 1.0, 1.0]}, days)
    t = hist.index.get_level_values("timestamp")[-1]
    live = pd.DataFrame({"timestamp": [t, t], "symbol": ["A", "Z"], "close": [3.0, 1.0]})
    p = check_parity(live, hist, 0.0)
    assert any("live missed B" in m for m in p.mismatches)
    assert any("Z: not in history" in m for m in p.mismatches)
    gone = pd.DataFrame({"timestamp": [t + pd.Timedelta(days=30)], "symbol": ["A"], "close": [1.0]})
    assert "no historical bars" in check_parity(gone, hist, 0.0).line()
    assert check_parity(pd.DataFrame(), hist, 0.0).line().startswith("parity: 0 live values")
    nan = pd.DataFrame({"timestamp": [t], "symbol": ["A"], "close": [np.nan]})
    hist_nan = hist.copy()
    hist_nan["close"] = np.nan
    assert check_parity(nan, hist_nan, 0.0).mismatches == ["2027-01-06 05:00:00+00:00: live missed B"]
    many = pd.DataFrame({"timestamp": [t] * 7, "symbol": [f"S{i}" for i in range(7)], "close": [0.0] * 7})
    assert "more)" in check_parity(many, hist, 0.0).line()


def test_compare_paper_with_simulation() -> None:
    days = CAL.sessions(date(2027, 1, 4), date(2027, 1, 8))
    bars = daily_frame({"A": [10.0] * 5}, days)
    sim = Backtest(
        BuyAndHold(BuyAndHoldParams(symbol="A", weight=0.1), StrategyEnv(symbols=("A",))), bars, calendar=CAL
    ).run()
    sim_fill = sim.fills.iloc[0]
    fill_day = pd.Timestamp(sim.fills.index[0]).tz_convert("America/New_York").date()
    at = datetime(fill_day.year, fill_day.month, fill_day.day, 15, tzinfo=UTC)
    paper = [
        FillRecord(
            "c1", "A", Side.BUY, float(sim_fill["quantity"]), float(sim_fill["price"]) * 1.001, 10.0, at
        ),
        FillRecord("c2", "Z", Side.BUY, 1, 5.0, 5.0, at),
    ]
    eq = daily_equity(sim)
    paper_eq: dict[date, float] = {d: float(v) - 3.0 for d, v in zip(eq.index, eq.to_numpy(), strict=True)}
    paper_eq[date(2030, 1, 1)] = 1.0  # not simulated: ignored
    t = compare(sim, paper, paper_eq)
    assert len(t.sessions) == len(eq)
    assert t.sessions["gap"].tolist() == pytest.approx([-3.0] * len(eq))
    assert t.mean_fill_diff_bps == pytest.approx(10.0)
    assert t.unmatched_paper == 1
    extra = len(sim.fills) - 1  # later 1-share rebalances of the simulation have no paper twin
    assert t.unmatched_sim == extra
    line = t.line()
    assert "gap -3" in line
    assert "+10.0 bps" in line
    assert f"1 paper / {extra} simulated" in line


def test_compare_with_no_fills_on_one_side() -> None:
    # 2026-12-17 incident: a side with no fills (model sleeve: no paper fills; reversal: no
    # simulated fills that day) made the outer join fail on index names.
    days = CAL.sessions(date(2027, 1, 4), date(2027, 1, 8))
    bars = daily_frame({"A": [10.0] * 5}, days)
    sim = Backtest(
        BuyAndHold(BuyAndHoldParams(symbol="A", weight=0.1), StrategyEnv(symbols=("A",))), bars, calendar=CAL
    ).run()
    curve = daily_equity(sim)
    eq: dict[date, float] = {d: float(v) for d, v in zip(curve.index, curve.to_numpy(), strict=True)}
    no_paper = compare(sim, [], eq)
    assert no_paper.fills.empty
    assert no_paper.unmatched_paper == 0
    assert no_paper.unmatched_sim == len(sim.fills)
    assert no_paper.mean_fill_diff_bps is None
    flat = dataclasses.replace(sim, fills=sim.fills.iloc[0:0])
    at = datetime(2027, 1, 5, 15, tzinfo=UTC)
    no_sim = compare(flat, [FillRecord("c1", "A", Side.BUY, 1, 10.0, 10.0, at)], eq)
    assert no_sim.unmatched_paper == 1
    assert no_sim.unmatched_sim == 0
    assert compare(flat, [], eq).fills.empty


def test_tracking_empty() -> None:
    empty = Tracking(pd.DataFrame(), pd.DataFrame())
    assert empty.line() == "tracking: nothing to compare yet"
    assert empty.mean_fill_diff_bps is None
    zero = Tracking(
        pd.DataFrame({"a": [1]}), pd.DataFrame({"paper_qty": [0.0], "paper_price": [9.0], "diff_bps": [1.0]})
    )
    assert zero.mean_fill_diff_bps is None
