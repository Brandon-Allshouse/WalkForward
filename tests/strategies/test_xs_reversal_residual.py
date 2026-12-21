"""Residual reversal: hand-computed beta and residual, sector references, the champion's clock, causality."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, sessions
from tests.strategies.conftest import assert_causal
from tests.strategies.test_xs_reversal import universe
from walkforward.config import PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.xs_reversal_residual import (
    XsReversalResidual,
    XsReversalResidualParams,
    rolling_beta,
)

D = sessions(date(2024, 1, 2), 12)

# Daily returns: SPY +1%, -2%, +3%; A +2%, -4%, +1%. Two-row betas: at D[2] (-0.04 - 0.02) / (-0.02 - 0.01)
# = 2, at D[3] (0.01 + 0.04) / (0.03 + 0.02) = 1. One-session residuals: D[2] -0.04 - 2 x -0.02 = 0,
# D[3] 0.01 - 1 x 0.03 = -0.02.
SPY = [100.0, 101.0, 98.98, 101.9494]
A = [50.0, 51.0, 48.96, 49.4496]


def env(symbols: list[str], **kw: object) -> StrategyEnv:
    fields: dict[str, object] = {"calendar": CAL, "universe": universe(symbols), **kw}
    return StrategyEnv(**fields)  # type: ignore[arg-type]


def make(**params: object) -> XsReversalResidual:
    p = XsReversalResidualParams.model_validate({"lookback_sessions": 1, "beta_sessions": 2, **params})
    return XsReversalResidual(p, env(["A", "B"]))


def column(frame: pd.DataFrame, symbol: str, name: str) -> np.ndarray:
    return frame.xs(symbol, level="symbol")[name].to_numpy()


def test_rolling_beta_hand_computed() -> None:
    y = np.array([np.nan, 0.02, -0.04, 0.01, np.nan])
    x = np.array([np.nan, 0.01, -0.02, 0.03, 0.01])
    np.testing.assert_allclose(rolling_beta(y, x, 2), [np.nan, np.nan, 2.0, 1.0, 1.0])  # last row carried


def test_market_residual_hand_computed() -> None:
    bars = pd.concat([daily("SPY", D[:4], SPY), daily("A", D[:4], A)])
    out = make().prepare(bars)
    np.testing.assert_allclose(column(out, "A", "xs_raw"), [np.nan, 0.02, -0.04, 0.01])
    np.testing.assert_allclose(column(out, "A", "xs_beta"), [np.nan, np.nan, 2.0, 1.0])
    np.testing.assert_allclose(column(out, "A", "xs_ret"), [np.nan, np.nan, 0.0, -0.02], atol=1e-12)
    np.testing.assert_allclose(column(out, "SPY", "xs_ret"), [np.nan, np.nan, 0.0, 0.0], atol=1e-12)
    # Two-session lookback at D[3]: A 49.4496 / 51 - 1, SPY 101.9494 / 101 - 1, beta 1.
    two = make(lookback_sessions=2).prepare(bars)
    expected = (49.4496 / 51 - 1) - 1.0 * (101.9494 / 101 - 1)
    assert column(two, "A", "xs_ret")[3] == pytest.approx(expected)


def test_sector_reference_and_fallback(tmp_path: Path) -> None:
    sector_map = tmp_path / "sectors.yaml"
    sector_map.write_text("market: SPY\nsectors:\n  XLK: [XLK, A]\n")
    p = XsReversalResidualParams(
        lookback_sessions=1, beta_sessions=2, basis="sector", sector_map=str(sector_map)
    )
    s = XsReversalResidual(p, env(["A", "B"]))
    assert s.reference("A") == "XLK"
    assert s.reference("B") == "SPY"  # unmapped: the market
    assert s.required_symbols() == ["SPY", "XLK"]
    flat = [400.0] * 4
    bars = pd.concat(
        [daily("SPY", D[:4], flat), daily("XLK", D[:4], SPY), daily("A", D[:4], A), daily("B", D[:4], A)]
    )
    out = s.prepare(bars)
    np.testing.assert_allclose(column(out, "A", "xs_ret"), [np.nan, np.nan, 0.0, -0.02], atol=1e-12)
    assert np.isnan(column(out, "B", "xs_beta")).all()  # SPY flat: no variance, no beta
    assert XsReversalResidual(XsReversalResidualParams(), env(["A"])).required_symbols() == ["SPY"]


def test_missing_reference_gives_no_residual() -> None:
    out = make().prepare(daily("A", D[:4], A))
    assert np.isnan(out["xs_ret"]).all()
    assert np.isfinite(out["xs_raw"].to_numpy()[1:]).all()


def test_long_only() -> None:
    with pytest.raises(ValueError, match="long-only"):
        XsReversalResidualParams(hedge_symbols=["SPY"])


def ranking_bars() -> pd.DataFrame:
    # D[2]: SPY -2%, A -4% (beta 2, residual 0), B -1% (two-row beta (-0.01 - 0) / (-0.02 - 0.01) = 1/3,
    # residual -0.01 + 0.02 / 3 < 0). Raw ranking picks A, residual ranking picks B.
    paths = {
        "SPY": SPY[:3] + [98.98] * 9,
        "A": A[:3] + [48.96] * 9,
        "B": [50.0, 50.0, 49.5] + [49.5] * 9,
    }
    return pd.concat([daily(s, D, p) for s, p in paths.items()])


def test_ranks_on_the_residual_with_the_champions_clock() -> None:
    s = make(n_long=1, hold_sessions=1)
    bars = ranking_bars()
    stamps = bars.index.get_level_values("timestamp").unique().sort_values()
    early = bars[bars.index.get_level_values("timestamp") <= stamps[1]]
    r = Backtest(make(n_long=1, hold_sessions=1), early).run()
    assert r.portfolio.fills == []  # D[1]: raw ranking exists, beta does not: nothing to buy
    pcfg = PortfolioConfig(max_position_fraction=1.0)
    r = Backtest(s, bars, portfolio=pcfg).run()
    first = r.portfolio.fills[0]
    assert first.symbol == "B"
    assert first.timestamp == stamps[3]  # decided on D[2]'s close
    clock = make(n_long=1, hold_sessions=3)
    Backtest(clock, early).run()
    assert clock.last_rebalance == D[1]  # the clock started with the raw ranking, as the champion's
    held = Backtest(make(n_long=1, hold_sessions=3), bars, portfolio=pcfg).run()
    assert held.portfolio.fills[0].timestamp == stamps[5]  # next due 3 sessions after D[1]: D[4]


def test_features_are_causal(tmp_path: Path) -> None:
    rng = np.random.default_rng(3)
    paths = {s: list(100 * np.cumprod(1 + rng.normal(0, 0.02, 12))) for s in ["SPY", "XLK", "A", "B"]}
    bars = pd.concat([daily(s, D, p) for s, p in paths.items()])
    assert_causal(lambda: make(lookback_sessions=2, beta_sessions=3), bars, [0, 1, 3, 5, 11])
    sector_map = tmp_path / "sectors.yaml"
    sector_map.write_text("market: SPY\nsectors:\n  XLK: [XLK, A]\n")
    assert_causal(
        lambda: make(lookback_sessions=2, beta_sessions=3, basis="sector", sector_map=str(sector_map)),
        bars,
        [0, 2, 4, 11],
    )
