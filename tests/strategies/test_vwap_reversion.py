"""VWAP mean reversion: session VWAP, z-score signal, entry/exit, causality."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, bars_from, sessions
from tests.strategies.conftest import assert_causal
from walkforward.config import PortfolioConfig
from walkforward.data.bars import Timeframe
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.vwap_reversion import VwapParams, VwapReversion, session_vwap

D = sessions(date(2024, 1, 2), 3)
NY = "America/New_York"


def session_bars(day: date, fn: object, symbol: str = "X", volume: float = 1e6) -> pd.DataFrame:
    starts = list(CAL.bar_starts(day, Timeframe.MIN1))
    px = [fn(i) for i in range(len(starts))]  # type: ignore[operator]
    return bars_from(symbol, starts, px, px, volume=volume)


def wiggle(i: int) -> float:
    """100 +- 0.05, with a dip to 98 at bar 60 and back to normal after."""
    if i == 60:
        return 98.0
    return 100.0 + (0.05 if i % 2 else -0.05)


def vwap(**kw: object) -> VwapReversion:
    params = {"lookback_bars": 20, "warmup_minutes": 0, **kw}
    return VwapReversion(VwapParams.model_validate(params), StrategyEnv(calendar=CAL))


def test_session_vwap_by_hand() -> None:
    starts = list(CAL.bar_starts(D[0], Timeframe.MIN1))[:3]
    bars = bars_from("X", starts, [10.0, 12.0, 13.0], [10.0, 12.0, 13.0])
    bars["volume"] = [100.0, 300.0, 0.0]
    out = session_vwap(bars).tolist()
    assert out == pytest.approx([10.0, 11.5, 11.5])  # zero-volume bar keeps the VWAP
    bars["volume"] = 0.0
    assert session_vwap(bars).tolist() == pytest.approx([10.0, 12.0, 13.0])  # no volume yet: the close


def test_signal_entry_and_exit() -> None:
    bars = session_bars(D[0], wiggle)
    f = vwap().prepare(bars)
    assert f["vw_z"].iloc[:19].isna().all()
    assert not np.isnan(f["vw_z"].iloc[19])  # 20-bar window
    assert f["vw_z"].iloc[60] < -2
    assert f["vw_entry"].iloc[60] == 1.0
    r = Backtest(vwap(), bars, portfolio=PortfolioConfig()).run()
    entry, exit_ = r.portfolio.fills[:2]
    assert entry.timestamp.tz_convert(NY).strftime("%H:%M") == "10:31"  # signal on the 10:30 bar
    assert entry.side.value == "buy"
    assert exit_.timestamp.tz_convert(NY).strftime("%H:%M") == "10:32"  # z back above 0 at 10:31
    assert r.forced_exits.empty


def test_entry_window_and_time_exit() -> None:
    f = vwap(warmup_minutes=90).prepare(session_bars(D[0], wiggle))
    assert f["vw_entry"].iloc[60] == 0.0  # 10:30 is inside the 90-minute warm-up
    # A position still open near the close is sold 10 minutes before it.
    stuck = session_bars(D[0], lambda i: 98.0 if 60 <= i < 300 else wiggle(i))
    r = Backtest(vwap(exit_z=-100.0, last_entry_minutes_before_close=0), stuck).run()
    assert r.portfolio.fills[-1].timestamp.tz_convert(NY).strftime("%H:%M") == "15:51"
    assert r.forced_exits.empty


def test_shorts_need_permission() -> None:
    spike = session_bars(D[0], lambda i: 102.0 if i == 60 else wiggle(i))
    assert Backtest(vwap(allow_short=True), spike).run().portfolio.fills == []
    s = VwapReversion(
        VwapParams(lookback_bars=20, warmup_minutes=0, allow_short=True),
        StrategyEnv(calendar=CAL, shorting_enabled=True),
    )
    r = Backtest(s, spike, portfolio=PortfolioConfig(shorting_enabled=True)).run()
    assert r.portfolio.fills[0].side.value == "sell"
    assert r.portfolio.fills[1].side.value == "buy"


def test_features_are_causal() -> None:
    rng = np.random.default_rng(0)
    noise = rng.normal(0, 0.2, 800)
    bars = pd.concat(
        [session_bars(d, lambda i, k=k: 100 + noise[(k * 390 + i) % 800]) for k, d in enumerate(D[:2])]
    )
    assert_causal(vwap, bars, [3, 19, 25, 389, 390, 500, 779])
