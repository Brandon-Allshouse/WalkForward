"""Volume-conditioned reversal: hand-computed volume ratio, skip and refill, split adjustment, causality."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, sessions
from tests.strategies.conftest import assert_causal
from tests.strategies.test_xs_reversal import universe
from walkforward.config import PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv
from walkforward.strategies.xs_reversal_volume import (
    VolumeDecision,
    XsReversalVolume,
    XsReversalVolumeParams,
    volume_picks,
)

D = sessions(date(2024, 1, 2), 12)


def env(symbols: list[str]) -> StrategyEnv:
    return StrategyEnv(calendar=CAL, universe=universe(symbols))


def make(**params: object) -> XsReversalVolume:
    p = XsReversalVolumeParams.model_validate({"lookback_sessions": 2, "volume_sessions": 3, **params})
    return XsReversalVolume(p, env(["A", "B", "C"]))


def with_volume(bars: pd.DataFrame, volume: list[float]) -> pd.DataFrame:
    out = bars.copy()
    out["volume"] = volume
    return out


def test_volume_ratio_hand_computed() -> None:
    # k = 2, n = 3. D[4]: mean(400, 400) / median(100, 200, 300) = 2. D[5]: mean(400, 1000) /
    # median(200, 300, 400) = 700 / 300. Before D[4] there are not 3 earlier bars.
    bars = with_volume(daily("A", D[:6], [50.0] * 6), [100.0, 200.0, 300.0, 400.0, 400.0, 1000.0])
    out = make().prepare(bars)
    np.testing.assert_allclose(out["vol_ratio"], [np.nan] * 4 + [2.0, 700 / 300])
    np.testing.assert_allclose(out["xs_ret"], [np.nan, np.nan, 0.0, 0.0, 0.0, 0.0])


def test_split_does_not_look_like_heavy_volume() -> None:
    # A 2:1 split on D[3]: raw close 100 -> 50, raw volume 100 -> 200. adj_factor (adjusted / raw close) is
    # 0.5 before the split, so adjusted volume (raw / adj_factor) is 200 throughout: ratio 1, not 2.
    bars = with_volume(daily("A", D[:6], [100.0] * 3 + [50.0] * 3), [100.0] * 3 + [200.0] * 3)
    raw = make().prepare(bars)
    np.testing.assert_allclose(raw["vol_ratio"].to_numpy()[4:], [2.0, 2.0])  # no factor: looks heavy
    bars[ADJ_FACTOR] = [0.5] * 3 + [1.0] * 3
    out = make().prepare(bars)
    np.testing.assert_allclose(out["vol_ratio"].to_numpy()[4:], [1.0, 1.0])
    np.testing.assert_allclose(out["xs_ret"].to_numpy()[2:], [0.0] * 4)  # adjusted closes: no -50% "drop"


def test_volume_picks_skips_and_refills() -> None:
    ratio = {"A": 3.0, "B": float("nan"), "C": 1.0, "D": 5.0, "E": 2.0}
    assert volume_picks(["A", "B", "C", "D"], ratio, 2.0, 2) == (["B", "C"], ["A"])
    assert volume_picks(["A", "B", "C", "D"], ratio, 2.0, 3) == (["B", "C"], ["A", "D"])  # ran out
    assert volume_picks(["E", "F"], ratio, 2.0, 2) == (["E", "F"], [])  # at the threshold, or unknown: kept


def test_long_only() -> None:
    with pytest.raises(ValueError, match="long-only"):
        XsReversalVolumeParams(hedge_symbols=["SPY"])


def test_skips_heavy_volume_loser_and_keeps_the_book_size() -> None:
    # lookback 1, volume window 2. Flat until D[3]; then A -10% on 5x volume, B -5% and C -1% on normal volume.
    flat = 3
    paths = {
        "A": [50.0] * flat + [45.0] * 9,
        "B": [50.0] * flat + [47.5] * 9,
        "C": [50.0] * flat + [49.5] * 9,
    }
    vols = {"A": [100.0] * flat + [500.0] + [100.0] * 8, "B": [100.0] * 12, "C": [100.0] * 12}
    bars = pd.concat([with_volume(daily(s, D, p), vols[s]) for s, p in paths.items()])
    s = make(lookback_sessions=1, volume_sessions=2, n_long=2, hold_sessions=1)
    r = Backtest(s, bars, portfolio=PortfolioConfig(max_position_fraction=0.5)).run()
    at_drop = next(d for d in s.decisions if d.session == D[3])
    assert at_drop == VolumeDecision(D[3], ("B", "C"), ("A",))
    assert s.decisions[0].session == D[1]  # the clock starts with the ranking, before ratios exist
    assert s.decisions[0].skipped == ()
    stamps = bars.index.get_level_values("timestamp").unique().sort_values()
    bought = {f.symbol for f in r.portfolio.fills if f.timestamp == stamps[4] and f.side.value == "buy"}
    assert bought == {"B", "C"}  # A skipped on the drop day, the book refilled to 2 names
    every3 = make(lookback_sessions=1, volume_sessions=2, n_long=2, hold_sessions=3)
    Backtest(every3, bars, portfolio=PortfolioConfig(max_position_fraction=0.5)).run()
    assert [d.session for d in every3.decisions] == [D[1], D[4], D[7], D[10]]


def test_all_skipped_keeps_holdings() -> None:
    paths = {"A": [50.0] * 3 + [45.0] * 3}
    bars = with_volume(daily("A", D[:6], paths["A"]), [100.0] * 3 + [500.0] * 3)
    s = XsReversalVolume(
        XsReversalVolumeParams(lookback_sessions=1, volume_sessions=2, hold_sessions=1), env(["A"])
    )
    Backtest(s, bars).run()
    assert any(d.kept == () and d.skipped == ("A",) for d in s.decisions)


def test_features_are_causal() -> None:
    rng = np.random.default_rng(5)
    parts = []
    for sym in ["A", "B", "C"]:
        b = daily(sym, D, list(100 * np.cumprod(1 + rng.normal(0, 0.02, 12))))
        parts.append(with_volume(b, list(rng.uniform(50, 500, 12))))
    assert_causal(make, pd.concat(parts), [0, 2, 5, 8, 11])
