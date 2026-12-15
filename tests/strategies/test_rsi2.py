"""RSI(2) reversion: Wilder RSI by hand, trend filter, exits, causality."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import daily, sessions
from tests.strategies.conftest import assert_causal
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import ADJ_FACTOR
from walkforward.strategies.rsi2 import Rsi2Params, Rsi2Reversion, rsi

D = sessions(date(2024, 1, 2), 40)


def test_rsi_by_hand() -> None:
    out = rsi(pd.Series([1.0, 2.0, 3.0, 2.0, 2.0]), 2)
    # gains 1,1,0,0 and losses 0,0,1,0 (Wilder smoothing, alpha 1/2) -> RSI 100, 100, 50, 50.
    assert np.isnan(out.iloc[0])
    assert np.isnan(out.iloc[1])
    assert out.iloc[2:].tolist() == pytest.approx([100.0, 50.0, 50.0])


def strategy(**kw: object) -> Rsi2Reversion:
    params = {"trend_sma": 20, "exit_sma": 0, **kw}
    return Rsi2Reversion(Rsi2Params.model_validate(params))


RISE = [100.0 + i for i in range(25)]  # 100..124
DIP = [121.0, 117.0]  # RSI(2): 25, then 8.3; the 20-day average is 115.85, still below 117


def uptrend_with_dip() -> pd.DataFrame:
    closes = RISE + DIP + [125.0 + i for i in range(10)]
    return daily("X", D[: len(closes)], closes)


def test_buys_the_dip_in_an_uptrend_and_sells_the_bounce() -> None:
    bars = uptrend_with_dip()
    f = strategy().prepare(bars)
    assert f["rsi"].iloc[26] == pytest.approx(100 - 100 / (1 + 0.25 / 2.75))
    assert f["rsi_trend"].iloc[26] == 1.0
    r = Backtest(strategy(), bars).run()
    entry, exit_ = r.portfolio.fills
    assert entry.timestamp == bars.index[27][0]  # decided on the close of the dip, bought next open
    assert exit_.timestamp == bars.index[28][0]  # RSI > 70 after the bounce
    assert r.forced_exits.empty


def test_no_entry_below_the_trend_and_time_exit() -> None:
    falling = daily("X", D[:12], [120.0 - 2 * i for i in range(12)])
    assert Backtest(strategy(), falling).run().portfolio.fills == []
    closes = RISE + DIP + [116.5, 116.2, 116.1, 116.0, 115.9]
    bars = daily("X", D[: len(closes)], closes)
    r = Backtest(strategy(max_hold_sessions=2, exit_above=99), bars).run()
    entry, exit_ = r.portfolio.fills[:2]
    sessions_between = D.index(exit_.timestamp.tz_convert("America/New_York").date()) - D.index(
        entry.timestamp.tz_convert("America/New_York").date()
    )
    assert sessions_between == 2
    assert r.forced_exits.empty


def test_moving_average_exit() -> None:
    bars = uptrend_with_dip()
    r = Backtest(strategy(exit_sma=3, exit_above=99), bars).run()
    assert len(r.portfolio.fills) == 2  # sold when the close went back above its 3-day average


def test_uses_adjusted_closes() -> None:
    bars = uptrend_with_dip()
    # A 2:1 split before bar 5 halves the raw prices; the adjustment factor undoes it.
    raw = bars.copy()
    raw.iloc[5:, :5] = raw.iloc[5:, :5] / 2
    raw[ADJ_FACTOR] = [0.5] * 5 + [1.0] * (len(raw) - 5)
    adj_view = strategy().prepare(raw)
    plain = strategy().prepare(bars.assign(**{ADJ_FACTOR: 0.5}))
    pd.testing.assert_series_equal(adj_view["rsi"], plain["rsi"])


def test_features_are_causal() -> None:
    rng = np.random.default_rng(3)
    closes = list(100 * np.cumprod(1 + rng.normal(0, 0.02, 35)))
    bars = pd.concat([daily("X", D[:35], closes), daily("Y", D[:35], closes[::-1])])
    assert_causal(lambda: strategy(exit_sma=3), bars, [0, 1, 4, 10, 20, 34])
