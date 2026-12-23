"""Regime gate: gate values by hand, entries blocked / exits kept, wrapping, causality."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import yaml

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
    REGIME_SCALE,
    REGIME_VALUE,
    RegimeGated,
    RegimeGateParams,
    block_entries,
    gate_scale,
    gate_values,
    gated_class,
    scale_entries,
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


# ---------------------------------------------------------------- exposure scaling
def test_switch_gate_with_low_gross_and_invert() -> None:
    c = closes(SPY=[10, 12, 11, 8])
    p = gate(signal="trend", window=2, threshold=0.0, low_gross=0.5)
    scale = gate_scale(c, p)
    # on at D[2] (12/11 - 1 > 0), off at D[3] (11/11.5 - 1 < 0): 1x and 0.5x; unknown before
    assert np.isnan(scale.iloc[1])
    assert scale.iloc[2] == 1.0
    assert scale.iloc[3] == 0.5
    inv = gate(signal="trend", window=2, threshold=0.0, low_gross=0.5, invert=True)
    _, on = gate_values(c, inv)
    assert np.isnan(on.iloc[1])
    assert list(on.iloc[2:]) == [0.0, 1.0]
    assert list(gate_scale(c, inv).iloc[2:]) == [0.5, 1.0]
    plain = gate_scale(c, gate(signal="trend", window=2, threshold=0.0))
    assert list(plain.iloc[2:]) == [1.0, 0.0]  # low_gross 0: off means no new exposure


def test_ramp_scale_by_hand() -> None:
    # breadth over SPY, A, B (window 2): session 1 SPY and A above their 2-day mean, B below -> 2/3;
    # session 2: none above -> 0; session 3: SPY and B above -> 2/3. Known one session later.
    c = closes(SPY=[100, 120, 100, 119], A=[1, 2, 1, 1], B=[4, 3, 2, 3])
    p = gate(signal="breadth", window=2, min_symbols=1, mode="ramp", low_gross=0.5)
    value, on = gate_values(c, p)
    scale = gate_scale(c, p)
    assert np.isnan(scale.iloc[1])
    assert value.iloc[2] == pytest.approx(2 / 3)
    assert scale.iloc[2] == pytest.approx(0.5 + 0.5 * 2 / 3)
    assert scale.iloc[3] == pytest.approx(0.5)  # breadth 0: the floor
    assert on.iloc[2] == 0.0  # below full exposure
    inv = gate(signal="breadth", window=2, min_symbols=1, mode="ramp", invert=True)
    s_inv = gate_scale(c, inv)
    assert s_inv.iloc[2] == pytest.approx(1 / 3)
    assert s_inv.iloc[3] == pytest.approx(1.0)
    assert gate_values(c, inv)[1].iloc[3] == 1.0


def test_target_vol_scale_by_hand() -> None:
    px = [100.0, 101.0, 100.0, 110.0, 99.0, 100.0, 101.0]
    c = closes(SPY=px)
    p = gate(signal="vol", window=2, rank_window=2, mode="target_vol", low_gross=0.3)
    value, on = gate_values(c, p)
    scale = gate_scale(c, p)
    r = np.diff(np.log(px))
    vol = {t: np.std(r[t - 2 : t], ddof=1) * np.sqrt(252) for t in range(2, 7)}  # vol at session t
    # session t trades on median(vol[t-2], vol[t-1]) / vol[t-1]
    assert np.isnan(value.iloc[3])
    for t in (4, 5, 6):
        ratio = (vol[t - 2] + vol[t - 1]) / 2 / vol[t - 1]
        assert value.iloc[t] == pytest.approx(ratio)
        assert scale.iloc[t] == pytest.approx(min(1.0, max(0.3, ratio)))
        assert on.iloc[t] == float(ratio >= 1)
    assert scale.iloc[5] < 1.0  # session 4's jump: vol above its median -> scaled down
    floor = gate_scale(c, gate(signal="vol", window=2, rank_window=2, mode="target_vol", low_gross=0.9))
    assert floor.iloc[5] == pytest.approx(0.9)


def test_scaling_params_are_checked_and_dropped_from_dumps_when_unset() -> None:
    with pytest.raises(ValueError, match="threshold"):
        gate(signal="trend", window=2)
    with pytest.raises(ValueError, match="ramp"):
        gate(signal="trend", window=2, mode="ramp")
    with pytest.raises(ValueError, match="target_vol"):
        gate(signal="vol_rank", window=2, mode="target_vol")
    with pytest.raises(ValueError, match="target_vol"):
        gate(signal="vol", window=2, mode="target_vol", invert=True)
    with pytest.raises(ValueError, match="low_gross"):
        gate(signal="vol", window=2, threshold=0.2, low_gross=1.5)
    plain = gate(signal="vol_rank", window=20, threshold=0.8).model_dump()
    assert not {"mode", "low_gross", "invert"} & set(plain)
    scaled = gate(signal="vol", window=20, mode="target_vol", low_gross=0.2).model_dump()
    assert scaled["mode"] == "target_vol"
    assert scaled["low_gross"] == 0.2
    assert "threshold" not in scaled
    assert "invert" not in scaled


def test_existing_gate_configs_dump_as_before() -> None:
    """Gate configs from before scaling: no new field appears in their params' dumps."""
    old = {"symbol", "signal", "window", "threshold", "rank_window", "min_symbols", "periods_per_year"}
    files = sorted(Path("configs/strategies/regime").glob("*.yaml"))
    checked = 0
    for f in files:
        regime = yaml.safe_load(f.read_text(encoding="utf-8"))["params"].get("regime")
        if regime is None or set(regime) - old:
            continue
        assert set(gate(**regime).model_dump()) <= old
        checked += 1
    assert checked >= 16


def test_scale_entries() -> None:
    c = ctx({"A": 10.0})
    assert scale_entries(None, 0.5, c) is None
    assert scale_entries({"A": 0.2, "B": 0.1}, 0.5, c) == {"A": 0.1, "B": 0.05}
    exit_only = [Order("A", Side.SELL, 10.0)]
    assert scale_entries(exit_only, 0.5, c) == exit_only
    with pytest.raises(ValueError, match="target-weight"):
        scale_entries([Order("B", Side.BUY, 1.0)], 0.5, c)


NEVER_ON = {"signal": "trend", "window": 2, "threshold": 10.0}  # close/SMA - 1 > 10: never on


def test_gated_xs_reversal_scales_targets_when_off() -> None:
    pcfg = PortfolioConfig(max_position_fraction=1.0)
    plain = Backtest(xs(None), xs_bars(UP_THEN_DOWN), portfolio=pcfg).run()
    s = xs({**NEVER_ON, "low_gross": 0.5})
    half = Backtest(s, xs_bars(UP_THEN_DOWN), portfolio=pcfg).run()

    def buys(r: Any) -> list[tuple[str, float, pd.Timestamp]]:
        return [(f.symbol, f.quantity, f.timestamp) for f in r.portfolio.fills if f.side is Side.BUY]

    # the first buy (D[1]'s decision) comes before the gate is known: full size in both
    assert buys(half)[0] == buys(plain)[0]
    # later rebalances get half the target weight: A is cut to half on the next rebalance, C bought at half
    sym_p, qty_p, ts_p = buys(plain)[-1]
    sym_h, qty_h, ts_h = buys(half)[-1]
    assert (sym_h, ts_h) == (sym_p, ts_p) == ("C", ts_p)
    assert qty_h == pytest.approx(qty_p / 2, abs=1.0)  # whole shares
    a_sells = [f.quantity for f in half.portfolio.fills if f.symbol == "A" and f.side is Side.SELL]
    assert a_sells[0] == pytest.approx(800 / 2, abs=30)  # resized to half at the next rebalance
    assert s.sessions_off > 0
    blocked = Backtest(xs(NEVER_ON), xs_bars(UP_THEN_DOWN), portfolio=pcfg).run()
    assert [b[0] for b in buys(blocked)] == ["A"]  # low_gross 0: only the pre-signal buy


def test_ungated_regime_null_is_the_inner_strategy() -> None:
    pcfg = PortfolioConfig(max_position_fraction=1.0)
    s = xs(None)
    g = build_strategy(
        "gated_xs_reversal",
        {"lookback_sessions": 1, "n_long": 1, "hold_sessions": 3, "gross": 0.4, "regime": None},
        StrategyEnv(calendar=CAL, universe=universe(["A", "B", "C"])),
    )
    assert isinstance(g, RegimeGated)
    assert g.required_symbols() == []
    bars = xs_bars(UP_THEN_DOWN)
    inner, wrapped = s.prepare(bars), g.prepare(bars)
    assert inner is not None
    assert wrapped is not None
    pd.testing.assert_frame_equal(wrapped, inner)
    a = Backtest(s, bars, portfolio=pcfg).run()
    b = Backtest(g, bars, portfolio=pcfg).run()
    assert [(f.symbol, f.quantity, f.timestamp) for f in a.portfolio.fills] == [
        (f.symbol, f.quantity, f.timestamp) for f in b.portfolio.fills
    ]
    assert g.sessions_off == 0
    assert g.sessions_on == len(D)


def test_scaled_gate_features_are_causal() -> None:
    ramp = {"signal": "vol_rank", "window": 2, "rank_window": 3, "mode": "ramp", "low_gross": 0.5}
    tvol = {"signal": "vol", "window": 2, "rank_window": 3, "mode": "target_vol"}
    bars = xs_bars(UP_THEN_DOWN)
    for regime in (ramp, tvol, {**TREND, "low_gross": 0.5, "invert": True}):
        assert_causal(lambda r=regime: xs(r), bars, [0, 3, 6, 7, 13])  # type: ignore[misc]
        f = xs(regime).prepare(bars)
        assert {REGIME_ON, REGIME_SCALE, REGIME_VALUE} <= set(f.columns)
        known = f[REGIME_SCALE].dropna()
        assert len(known) > 0
        assert ((known >= 0) & (known <= 1)).all()
