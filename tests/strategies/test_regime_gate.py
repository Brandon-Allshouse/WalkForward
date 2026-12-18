"""Regime gate: gate values by hand, entries blocked / exits kept, wrapping, causality."""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, bars_from, daily, minutes, sessions
from tests.strategies.conftest import assert_causal
from tests.strategies.test_orb import price as orb_price
from tests.strategies.test_xs_reversal import universe
from walkforward.config import PortfolioConfig
from walkforward.data.bars import Timeframe
from walkforward.engine.backtest import Backtest
from walkforward.engine.dataview import CrossSection
from walkforward.engine.orders import Order, OrderType, Side
from walkforward.strategies.base import Context, StrategyEnv
from walkforward.strategies.orb import OpeningRangeBreakout
from walkforward.strategies.regime_gate import (
    REGIME_ON,
    REGIME_VALUE,
    RegimeGated,
    RegimeGateParams,
    block_entries,
    gate_values,
    gated_class,
)
from walkforward.strategies.registry import build_strategy, strategy_class
from walkforward.strategies.xs_reversal import XsReversal

D = sessions(date(2024, 1, 2), 14)


def closes(**cols: list[float]) -> pd.DataFrame:
    n = len(next(iter(cols.values())))
    return pd.DataFrame(cols, index=pd.Index(D[:n], name="session"), dtype=float)


def gate(**kw: Any) -> RegimeGateParams:
    return RegimeGateParams.model_validate(kw)


# ---------------------------------------------------------------- gate values
def test_trend_gate_is_lagged_one_session() -> None:
    c = closes(SPY=[10, 12, 11, 8])
    value, on = gate_values(c, gate(signal="trend", window=2, threshold=0.0))
    # raw gaps: NaN, 12/11-1, 11/11.5-1, 8/9.5-1; known one session later
    assert np.isnan(value.iloc[0])
    assert np.isnan(value.iloc[1])
    assert value.iloc[2] == pytest.approx(12 / 11 - 1)
    assert value.iloc[3] == pytest.approx(11 / 11.5 - 1)
    assert np.isnan(on.iloc[1])
    assert on.iloc[2] == 1.0
    assert on.iloc[3] == 0.0


def test_vol_and_rank_gates_are_on_below_the_threshold() -> None:
    c = closes(SPY=[100, 101, 100, 110, 99, 100])
    value, on = gate_values(c, gate(signal="vol", window=2, threshold=0.5))
    assert np.isnan(value.iloc[2])
    calm = np.std(np.log([1.01, 100 / 101]), ddof=1) * np.sqrt(252)
    assert value.iloc[3] == pytest.approx(calm)
    assert on.iloc[3] == 1.0
    wild = np.std(np.log([1.1, 99 / 110]), ddof=1) * np.sqrt(252)
    assert value.iloc[5] == pytest.approx(wild)
    assert on.iloc[5] == 0.0
    rank, on_rank = gate_values(c, gate(signal="vol_rank", window=2, rank_window=2, threshold=0.8))
    assert rank.iloc[4] == pytest.approx(1.0)
    assert on_rank.iloc[4] == 0.0


def test_drawdown_and_breadth_gates() -> None:
    c = closes(SPY=[100, 120, 100, 119], A=[1, 2, 3, 4], B=[4, 3, 2, 1])
    value, on = gate_values(c, gate(signal="drawdown", window=2, threshold=-0.10))
    assert value.iloc[3] == pytest.approx(100 / 120 - 1)
    assert on.iloc[3] == 0.0
    assert value.iloc[2] == pytest.approx(0.0)
    assert on.iloc[2] == 1.0
    share, on_b = gate_values(c, gate(signal="breadth", window=2, threshold=0.5, min_symbols=2))
    # session 1: SPY and A above their 2-day mean, B below -> 2/3, known at session 2
    assert share.iloc[2] == pytest.approx(2 / 3)
    assert on_b.iloc[2] == 1.0
    members, _ = gate_values(
        c, gate(signal="breadth", window=2, threshold=0.5, min_symbols=1), lambda d: {"B"}
    )
    assert members.iloc[2] == 0.0


def test_missing_gate_symbol_fails_loudly() -> None:
    with pytest.raises(ValueError, match="QQQ"):
        gate_values(closes(SPY=[1, 2]), gate(signal="trend", window=2, threshold=0.0, symbol="QQQ"))


# ---------------------------------------------------------------- blocking entries
class FakeView:
    def __init__(self, prices: dict[str, float]) -> None:
        self.prices = prices

    def cross_section(self, *fields: str) -> CrossSection:
        symbols = tuple(self.prices)
        return CrossSection(symbols, {"close": np.array([self.prices[s] for s in symbols])})


def ctx(positions: dict[str, float], equity: float = 10_000.0) -> Context:
    return Context(calendar=CAL, equity=equity, positions=positions)


def test_block_entries_orders() -> None:
    c = ctx({"A": 10.0, "S": -5.0})
    orders = [
        Order("A", Side.SELL, 10.0, OrderType.STOP, stop_price=9.0),  # exit: kept
        Order("A", Side.BUY, 1.0),  # adds: dropped
        Order("B", Side.BUY, 3.0),  # new: dropped
        Order("S", Side.BUY, 5.0),  # covers a short: kept
        Order("S", Side.SELL, 1.0),  # adds to a short: dropped
        Order("A", Side.SELL, 15.0),  # flips to short: dropped
        Order("Z", Side.SELL, 1.0),  # flat: dropped
    ]
    kept = block_entries(orders, c, FakeView({}))  # type: ignore[arg-type]
    assert kept == [orders[0], orders[3]]
    assert block_entries(None, c, FakeView({})) is None  # type: ignore[arg-type]


def test_block_entries_targets() -> None:
    c = ctx({"A": 10.0, "B": 10.0, "C": 10.0, "D": 10.0})  # A, B, C, D each $10 x 10 = 1% of $10k
    view = FakeView({"A": 10.0, "B": 10.0, "C": 10.0})
    targets = {"A": 0.005, "B": 0.05, "C": -0.01, "D": 0.02, "E": 0.1}
    out = block_entries(targets, c, view)  # type: ignore[arg-type]
    # A shrinks (allowed), B capped at its current 1%, C would flip -> closed, D unpriced -> kept at
    # its target, E is new -> left out (stays flat)
    assert out == {"A": 0.005, "B": pytest.approx(0.01), "D": 0.02}


# ---------------------------------------------------------------- wrapped strategies
def xs_bars(spy: list[float]) -> pd.DataFrame:
    paths = {
        "A": [50.0] * 3 + [45.0] * 11,  # drops on D[3]
        "B": [50.0] * 14,
        "C": [50.0] * 10 + [40.0] * 4,  # drops on D[10], a rebalance day
        "SPY": spy,
    }
    return pd.concat([daily(s, D, p) for s, p in paths.items()])


def xs(regime: dict[str, Any] | None) -> Any:
    env = StrategyEnv(calendar=CAL, universe=universe(["A", "B", "C"]))
    params: dict[str, Any] = {"lookback_sessions": 1, "n_long": 1, "hold_sessions": 3, "gross": 0.4}
    if regime is None:
        return build_strategy("xs_reversal", params, env)
    return build_strategy("gated_xs_reversal", {**params, "regime": regime}, env)


UP_THEN_DOWN = [400.0 + 10 * i for i in range(6)] + [440.0 - 20 * i for i in range(8)]
TREND = {"signal": "trend", "window": 2, "threshold": 0.0}


def test_gated_xs_reversal_stops_entering_when_off() -> None:
    pcfg = PortfolioConfig(max_position_fraction=1.0)
    plain = Backtest(xs(None), xs_bars(UP_THEN_DOWN), portfolio=pcfg).run()
    s = xs(TREND)
    gated = Backtest(s, xs_bars(UP_THEN_DOWN), portfolio=pcfg).run()

    def buys(r: Any) -> list[tuple[str, pd.Timestamp]]:
        return [(f.symbol, f.timestamp) for f in r.portfolio.fills if f.side is Side.BUY]

    assert "C" in [sym for sym, _ in buys(plain)]
    gated_buys = buys(gated)
    assert gated_buys
    assert all(sym != "C" for sym, _ in gated_buys)
    off_from = pd.Timestamp(D[8], tz="America/New_York")  # off from D[7]'s decision: no fill from D[8]
    assert all(ts < off_from for _, ts in gated_buys)
    assert gated.portfolio.quantity("A") == 0  # A is still sold (exits pass)
    assert s.sessions_off > 0
    assert s.sessions_on > 0


def test_gated_xs_reversal_trades_like_the_inner_when_always_on() -> None:
    always = {"signal": "trend", "window": 2, "threshold": -1.0}  # close/SMA - 1 > -1: always on
    pcfg = PortfolioConfig(max_position_fraction=1.0)
    a = Backtest(xs(None), xs_bars(UP_THEN_DOWN), portfolio=pcfg).run()
    b = Backtest(xs(always), xs_bars(UP_THEN_DOWN), portfolio=pcfg).run()
    assert [(f.symbol, f.quantity, f.timestamp) for f in a.portfolio.fills] == [
        (f.symbol, f.quantity, f.timestamp) for f in b.portfolio.fills
    ]


def orb_bars(spy_closes: list[float]) -> pd.DataFrame:
    days = sessions(date(2024, 1, 2), len(spy_closes))
    parts = []
    for d, spy in zip(days, spy_closes, strict=True):
        starts = list(CAL.bar_starts(d, Timeframe.MIN1))
        px = [orb_price(i) for i in range(len(starts))]
        parts.append(bars_from("X", starts, px, px))
        parts.append(minutes("SPY", d, spy))
    return pd.concat(parts).sort_index()


def gated_orb(regime: dict[str, Any]) -> Any:
    return build_strategy(
        "gated_orb", {"regime": regime}, StrategyEnv(calendar=CAL, bar=pd.Timedelta(minutes=1))
    )


def test_gated_orb_blocks_breakouts_but_not_stops() -> None:
    s = gated_orb(TREND)
    r = Backtest(s, orb_bars([400.0, 390.0, 380.0])).run()  # SPY falling: off on the third session
    days = sessions(date(2024, 1, 2), 3)
    buys = {
        pd.Timestamp(f.timestamp).tz_convert("America/New_York").date()
        for f in r.portfolio.fills
        if f.side is Side.BUY
    }
    assert buys == {days[0], days[1]}  # unknown -> on for the first two sessions
    sells = [f for f in r.portfolio.fills if f.side is Side.SELL]
    assert len(sells) == 2  # each entry still stopped out
    assert s.required_symbols() == ["SPY"]
    assert s.horizon == "intraday"
    assert isinstance(s.inner, OpeningRangeBreakout)


def test_gated_features_are_causal() -> None:
    assert_causal(lambda: xs(TREND), xs_bars(UP_THEN_DOWN), [0, 2, 6, 7, 13])
    bars = orb_bars([400.0, 390.0, 380.0])
    n = len(bars.index.get_level_values("timestamp").unique())
    assert_causal(lambda: gated_orb(TREND), bars, [0, 389, 390, 400, n - 1])
    f = gated_orb(TREND).prepare(bars)
    assert {REGIME_ON, REGIME_VALUE, "orb_signal"} <= set(f.columns)


def test_breadth_gate_uses_members_for_universe_strategies() -> None:
    s = xs({"signal": "breadth", "window": 2, "threshold": 0.5, "min_symbols": 1})
    assert s.required_symbols() == []
    f = s.prepare(xs_bars(UP_THEN_DOWN))
    # members A, B, C (SPY isn't one): on D[4], A had dropped on D[3] and B, C are flat -> 0 of 3 above
    spy_rows = f.xs("SPY", level="symbol")
    assert spy_rows[REGIME_VALUE].iloc[4] == 0.0
    plain = build_strategy(
        "gated_orb",
        {"regime": {"signal": "breadth", "window": 2, "threshold": 0.5}},
        StrategyEnv(calendar=CAL),
    )
    assert isinstance(plain, RegimeGated)
    assert plain._members() is None  # not a universe strategy: every symbol counts


def test_registry_builds_gated_classes() -> None:
    cls = strategy_class("gated_xs_reversal")
    assert cls is gated_class(XsReversal)  # cached: one class per inner strategy
    assert cls.needs_universe
    assert cls.name == "gated_xs_reversal"
    with pytest.raises(ValueError, match="regime"):
        build_strategy("gated_xs_reversal", {})
    with pytest.raises(ValueError, match="can't be gated"):
        strategy_class("gated_buy_hold")
    with pytest.raises(ValueError, match="can't be gated"):
        strategy_class("gated_gated_orb")
    with pytest.raises(ValueError, match="unknown strategy"):
        strategy_class("gated_nope")
