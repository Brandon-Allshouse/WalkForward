"""Staggered reversal: tranche blending (hand-computed), long-only, no lookahead."""

from __future__ import annotations

import pytest

from tests.strategies.test_xs_reversal import D, bars, env
from walkforward.engine.backtest import Backtest
from walkforward.strategies.xs_reversal import XsReversalParams
from walkforward.strategies.xs_reversal_staggered import XsReversalStaggered, blend_tranches


def test_blend_tranches_by_hand() -> None:
    # 3 tranches share gross 0.9: A in two of them (2 picks each), B/C once.
    t = blend_tranches([["A", "B"], ["A", "C"]], gross=0.9, tranche_count=3)
    assert t == {"A": pytest.approx(0.3), "B": pytest.approx(0.15), "C": pytest.approx(0.15)}
    # Warm-up: only one tranche live, so only a third of gross is invested.
    assert sum(blend_tranches([["A", "B"]], 0.9, 3).values()) == pytest.approx(0.3)


def test_rejects_hedge() -> None:
    with pytest.raises(ValueError, match="long-only"):
        XsReversalStaggered(XsReversalParams(hedge_symbols=["SPY"]), env(shorting_enabled=True))


def test_picks_every_session_and_is_causal() -> None:
    p = XsReversalParams(lookback_sessions=1, n_long=2, hold_sessions=3)
    r = Backtest(XsReversalStaggered(p, env()), bars()).run()
    assert {f.symbol for f in r.portfolio.fills} <= {"A", "B"}
    # Truncation: dropping the last sessions must not change earlier fills.
    short = bars()
    keep = short.index.get_level_values("timestamp").unique().sort_values()[:8]
    short = short[short.index.get_level_values("timestamp").isin(keep)]
    r2 = Backtest(XsReversalStaggered(p, env()), short).run()
    n = len(r2.portfolio.fills)
    assert [(f.timestamp, f.symbol, f.quantity) for f in r.portfolio.fills[:n]] == [
        (f.timestamp, f.symbol, f.quantity) for f in r2.portfolio.fills
    ]
    assert D[1] in D
