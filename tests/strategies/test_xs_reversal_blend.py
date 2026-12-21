"""Reversal + market sleeve: weights (hand-computed), limits, refill after the holding limit, no lookahead."""

from __future__ import annotations

import pytest

from tests.strategies.conftest import assert_causal
from tests.strategies.test_xs_reversal import bars, env
from walkforward.config import PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.strategies.xs_reversal_blend import XsReversalBlend, XsReversalBlendParams, blend_targets


def test_blend_targets_by_hand() -> None:
    # 50% over two market ETFs (25% each), the other 40% of a 0.9 gross over two picks (20% each).
    t = blend_targets(["A", "B"], ["M1", "M2"], market_weight=0.5, gross=0.9)
    assert t == {"M1": pytest.approx(0.25), "M2": pytest.approx(0.25), "A": pytest.approx(0.2),
                 "B": pytest.approx(0.2)}  # fmt: skip
    # nine sector ETFs at 50% and ten picks at 50%: 5.56% and 5% each, all under the 10% cap
    nine = blend_targets([f"S{i}" for i in range(10)], [f"X{i}" for i in range(9)], 0.5, 1.0)
    assert nine["X0"] == pytest.approx(0.5 / 9)
    assert nine["S0"] == pytest.approx(0.05)
    assert sum(nine.values()) == pytest.approx(1.0)


def test_params_and_limits() -> None:
    with pytest.raises(ValueError, match="long-only"):
        XsReversalBlendParams(hedge_symbols=["SPY"])
    with pytest.raises(ValueError, match="leave part"):
        XsReversalBlendParams(market_weight=0.6, gross=0.5)
    with pytest.raises(ValueError, match="duplicates"):
        XsReversalBlendParams(market_symbols=["SPY", "SPY"])
    with pytest.raises(ValueError, match="cap"):  # SPY alone at 50% breaks the 10% per-position cap
        XsReversalBlend(XsReversalBlendParams(market_symbols=["SPY"], market_weight=0.5), env())
    s = XsReversalBlend(XsReversalBlendParams(market_symbols=["SPY"], market_weight=0.1), env())
    assert s.required_symbols() == ["SPY"]


def run(hold: int) -> list[tuple[str, str, str, int]]:
    p = XsReversalBlendParams(lookback_sessions=1, n_long=2, hold_sessions=hold, market_symbols=["SPY"],
                              market_weight=0.1)  # fmt: skip
    pcfg = PortfolioConfig(max_position_fraction=0.5, min_rebalance_fraction=0.005)
    r = Backtest(XsReversalBlend(p, env()), bars(), portfolio=pcfg).run()
    stamps = list(bars().index.get_level_values("timestamp").unique().sort_values())
    return [(f.symbol, f.side.value, f.reason.value, stamps.index(f.timestamp)) for f in r.portfolio.fills]


def test_rebalance_buys_picks_and_market_and_refills_after_the_holding_limit() -> None:
    fills = run(hold=5)
    # D[1]'s close: A (-10%) and B (-5%) at 45% each, SPY at 10% (25 shares of $400), filled at D[2].
    first = sorted((s, side) for s, side, _, i in fills if i == 2)
    assert first == [("A", "buy"), ("B", "buy"), ("SPY", "buy")]
    # The 5-session limit closes all three at D[7]; the next rebalance is D[6] + 5 = D[11] (fills at
    # D[12], after the data), so the picks stay out, but SPY is bought back at D[8].
    spy = [(side, reason, i) for s, side, reason, i in fills if s == "SPY"]
    assert spy == [("buy", "strategy", 2), ("sell", "forced_holding_limit", 7), ("buy", "strategy", 8)]
    a = [(side, reason, i) for s, side, reason, i in fills if s == "A"]
    assert a == [("buy", "strategy", 2), ("sell", "forced_holding_limit", 7)]


def test_rebalance_rebuys_market_with_the_picks() -> None:
    # hold 3: rebalances on D[1], D[4], D[7]; the forced sells at D[7] are bought back by D[7]'s rebalance.
    spy = [(side, reason, i) for s, side, reason, i in run(hold=3) if s == "SPY"]
    assert spy == [("buy", "strategy", 2), ("sell", "forced_holding_limit", 7), ("buy", "strategy", 8)]


def test_truncation_no_lookahead() -> None:
    def make() -> XsReversalBlend:
        return XsReversalBlend(XsReversalBlendParams(lookback_sessions=2), env())

    assert_causal(make, bars(), [0, 1, 2, 5, 11])
    # Decisions too: cutting the data must not change earlier fills.
    full = run(hold=5)
    p = XsReversalBlendParams(lookback_sessions=1, n_long=2, hold_sessions=5, market_symbols=["SPY"],
                              market_weight=0.1)  # fmt: skip
    pcfg = PortfolioConfig(max_position_fraction=0.5, min_rebalance_fraction=0.005)
    short = bars()
    keep = short.index.get_level_values("timestamp").unique().sort_values()[:8]
    short = short[short.index.get_level_values("timestamp").isin(keep)]
    r = Backtest(XsReversalBlend(p, env()), short, portfolio=pcfg).run()
    assert len(r.portfolio.fills) > 0
    assert [(f.symbol, f.side.value) for f in r.portfolio.fills] == [
        (s, side) for s, side, _, i in full if i < 8
    ]
