"""Intraday momentum: the first half hour's return, the 15:30 entry, the engine's flatten as the exit."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, daily, minutes, sessions
from walkforward.config import PortfolioConfig
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import ADJ_FACTOR, StrategyEnv
from walkforward.strategies.intraday_momentum import (
    SIGNAL,
    IntradayMomentum,
    IntradayMomentumParams,
    first_period_return,
)

NY = "America/New_York"
D = sessions(date(2024, 1, 2), 2)  # Tue Jan 2, Wed Jan 3


def ny(t: pd.Timestamp) -> str:
    return t.tz_convert(NY).strftime("%Y-%m-%d %H:%M")


def two_days(symbol: str = "SPY", day2: float = 102.0) -> pd.DataFrame:
    """Day 1 flat at 100; day 2 opens at 101 and is at `day2` from the 09:59 bar (closing at 10:00) on."""
    return pd.concat(
        [minutes(symbol, D[0], 100.0), minutes(symbol, D[1], lambda i: 101.0 if i < 29 else day2)]
    )


def test_first_half_hour_return_by_hand() -> None:
    bars = two_days()
    r = first_period_return(bars, CAL, 30)
    day = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).tz_convert(NY)
    assert r[day.date == D[0]].isna().all()  # no previous session
    d2 = r[day.date == D[1]].to_numpy()
    assert np.isnan(d2[:29]).all()  # bars ending before 10:00
    assert d2[29:] == pytest.approx(102 / 100 - 1)  # previous close 100 -> 102 at 10:00
    # adjusted: a dividend between the sessions scales the previous close (factor 0.99 -> 99)
    adj = bars.copy()
    adj[ADJ_FACTOR] = np.where(day.date == D[0], 0.99, 1.0)
    assert first_period_return(adj, CAL, 30)[day.date == D[1]].iloc[-1] == pytest.approx(102 / 99 - 1)
    # a missing 09:59 bar: the last bar ending by 10:00 (09:58, still 101)
    gap = bars.drop(bars.index[390 + 29])
    g = first_period_return(gap, CAL, 30)
    assert g.iloc[390 + 29] == pytest.approx(101 / 100 - 1)


def test_signal_is_causal_under_truncation() -> None:
    bars = pd.concat([two_days("SPY"), two_days("QQQ", 99.0)]).sort_index()
    full = first_period_return(bars, CAL, 30)
    for cut in (390 * 2 + 10, 390 * 2 + 58, 390 * 2 + 60, 390 * 4 - 1):  # rows of both symbols interleave
        part = first_period_return(bars.iloc[:cut], CAL, 30)
        pd.testing.assert_series_equal(part, full.iloc[:cut])


def run(params: IntradayMomentumParams, bars: pd.DataFrame, **portfolio: object) -> Backtest:
    s = IntradayMomentum(
        params, StrategyEnv(calendar=CAL, shorting_enabled=bool(portfolio.get("shorting_enabled")))
    )
    return Backtest(s, bars, portfolio=PortfolioConfig.model_validate(portfolio))


def test_long_at_1530_flat_at_the_last_bar() -> None:
    r = run(IntradayMomentumParams(), two_days(), intraday_flatten_minutes_before_close=1).run()
    fills = r.portfolio.fills
    assert [(ny(f.timestamp), f.side.value, f.reason.value) for f in fills] == [
        ("2024-01-03 15:30", "buy", "strategy"),  # decided on the 15:29 bar
        ("2024-01-03 15:59", "sell", "forced_intraday_close"),
    ]
    assert fills[0].quantity == 98  # floor(10% of $100k / $102)
    default = run(IntradayMomentumParams(), two_days()).run().portfolio.fills
    assert ny(default[1].timestamp) == "2024-01-03 15:55"  # the system's 5-minute flatten


def test_down_signal_short_only_when_allowed() -> None:
    down = two_days(day2=98.0)
    assert run(IntradayMomentumParams(), down).run().portfolio.fills == []  # long only
    blocked = run(IntradayMomentumParams(allow_short=True), down).run()  # shorting off in the account
    assert blocked.portfolio.fills == []
    r = run(
        IntradayMomentumParams(allow_short=True),
        down,
        shorting_enabled=True,
        intraday_flatten_minutes_before_close=1,
    ).run()
    assert [(ny(f.timestamp), f.side.value) for f in r.portfolio.fills] == [
        ("2024-01-03 15:30", "sell"),
        ("2024-01-03 15:59", "buy"),
    ]


def test_threshold_and_one_entry_a_session() -> None:
    small = two_days(day2=100.05)  # +5 bps
    assert run(IntradayMomentumParams(threshold=0.001), small).run().portfolio.fills == []
    assert len(run(IntradayMomentumParams(threshold=0.0001), small).run().portfolio.fills) == 2
    s = IntradayMomentum(IntradayMomentumParams(), StrategyEnv(calendar=CAL))
    s.entered["SPY"] = D[1]
    assert Backtest(s, two_days()).run().portfolio.fills == []


def test_half_day_enters_at_1230() -> None:
    days = [date(2024, 7, 2), date(2024, 7, 3)]  # July 3 closes at 13:00
    bars = pd.concat([minutes("SPY", days[0], 100.0), minutes("SPY", days[1], 101.0)])
    fills = run(IntradayMomentumParams(), bars, intraday_flatten_minutes_before_close=1).run().portfolio.fills
    assert [ny(f.timestamp) for f in fills] == ["2024-07-03 12:30", "2024-07-03 12:59"]


def test_needs_intraday_bars() -> None:
    s = IntradayMomentum(IntradayMomentumParams())
    with pytest.raises(ValueError, match="intraday"):
        s.prepare(daily("SPY", D, [1.0, 1.0]))
    out = IntradayMomentum(IntradayMomentumParams(), StrategyEnv(calendar=CAL)).prepare(two_days())
    assert list(out.columns) == [SIGNAL]
