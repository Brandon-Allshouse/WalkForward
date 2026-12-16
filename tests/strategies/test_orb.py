"""Opening range breakout: range, first breakout, stop, time exit, causality."""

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
from walkforward.strategies.orb import OpeningRangeBreakout, OrbParams, session_bounds

D = sessions(date(2024, 1, 2), 3)
NY = "America/New_York"


def price(i: int) -> float:
    """Range 99..101 in the first 30 minutes, breakout at bar 40, stop hit at bar 60."""
    if i < 30:
        return 101.0 if i == 10 else 99.0 if i == 20 else 100.0
    if i < 40:
        return 100.5
    if i == 40:
        return 102.0
    if i < 60:
        return 102.5
    return 98.0


def session_bars(day: date, fn: object = price, symbol: str = "X") -> pd.DataFrame:
    starts = list(CAL.bar_starts(day, Timeframe.MIN1))
    px = [fn(i) for i in range(len(starts))]  # type: ignore[operator]
    return bars_from(symbol, starts, px, px)


def orb(**kw: object) -> OpeningRangeBreakout:
    return OpeningRangeBreakout(OrbParams.model_validate(kw), StrategyEnv(calendar=CAL))


def test_prepare_range_and_first_breakout() -> None:
    bars = session_bars(D[0])
    f = orb().prepare(bars)
    assert f["orb_high"].iloc[:29].isna().all()
    assert (f["orb_high"].iloc[29], f["orb_low"].iloc[29]) == (101.0, 99.0)
    signals = np.flatnonzero(f["orb_signal"].to_numpy())
    assert signals.tolist() == [40]  # only the first close above the range high
    assert f["orb_signal"].iloc[40] == 1.0


def test_short_signal_only_when_allowed_and_entry_cutoff() -> None:
    down = session_bars(D[0], lambda i: 100.0 if i < 30 else 98.0)
    assert orb().prepare(down)["orb_signal"].abs().sum() == 0
    f = orb(allow_short=True).prepare(down)
    assert f["orb_signal"].iloc[30] == -1.0
    assert f["orb_signal"].abs().sum() == 1
    late = session_bars(D[0], lambda i: 100.0 if i < 340 else 105.0)  # breaks out at 15:10
    assert orb(last_entry_minutes_before_close=60).prepare(late)["orb_signal"].sum() == 0
    assert orb(last_entry_minutes_before_close=30).prepare(late)["orb_signal"].sum() == 1


def test_session_bounds_half_day() -> None:
    half = date(2024, 11, 29)
    _, closes = session_bounds(session_bars(half), CAL)
    assert pd.Timestamp(int(closes[0]), tz="UTC").tz_convert(NY).hour == 13


def test_backtest_entry_stop_and_one_trade_per_day() -> None:
    bars = session_bars(D[0])
    r = Backtest(orb(), bars, portfolio=PortfolioConfig()).run()
    entry, stop = r.portfolio.fills
    assert entry.timestamp.tz_convert(NY).strftime("%H:%M") == "10:11"  # bar 41, after the bar-40 signal
    assert entry.quantity == 98  # floor(10% of $100k / 102)
    assert stop.timestamp.tz_convert(NY).strftime("%H:%M") == "10:30"  # bar 60 gaps below the 99 stop
    assert stop.reference_price == 98.0  # worse of open (98) and stop (99)
    assert r.forced_exits.empty


def test_time_exit_before_the_engine_flatten() -> None:
    bars = session_bars(D[0], lambda i: 100.0 if i < 30 else 101.0 + 0.001 * i)
    r = Backtest(orb(), bars).run()
    _, exit_ = r.portfolio.fills
    assert exit_.timestamp.tz_convert(NY).strftime("%H:%M") == "15:51"  # sent at 15:50 (10 min before)
    assert r.forced_exits.empty


def test_short_entries_need_shorting_enabled() -> None:
    bars = session_bars(D[0], lambda i: 100.0 if i < 30 else 98.0)
    off = Backtest(orb(allow_short=True), bars).run()
    assert off.portfolio.fills == []
    env = StrategyEnv(calendar=CAL, shorting_enabled=True)
    s = OpeningRangeBreakout(OrbParams(allow_short=True), env)
    on = Backtest(s, bars, portfolio=PortfolioConfig(shorting_enabled=True)).run()
    assert on.portfolio.fills[0].side.value == "sell"
    assert len(on.portfolio.fills) == 2  # stop at the range high or time exit closes it


def test_features_are_causal() -> None:
    bars = pd.concat(
        [session_bars(D[0]), session_bars(D[1], lambda i: 100 + (i % 7) - 3), session_bars(D[0], symbol="Y")]
    )
    assert_causal(lambda: orb(allow_short=True), bars, [5, 29, 30, 41, 389, 390, 420, 779])


def test_params_validation() -> None:
    with pytest.raises(ValueError, match="exit_minutes_before_close"):
        OrbParams(exit_minutes_before_close=5)


def test_first_bar_alone_is_not_a_complete_range() -> None:
    """A live window can hold only the session's first bar; the range must still read as incomplete."""
    first = session_bars(D[0]).iloc[:1]
    known = OpeningRangeBreakout(
        OrbParams(range_minutes=30), StrategyEnv(calendar=CAL, bar=Timeframe.MIN1.length)
    )
    f = known.prepare(first)
    assert np.isnan(f["orb_high"].iloc[0])
    assert f["orb_signal"].iloc[0] == 0
    # without the run's bar size a single bar looks like a daily bar: the range would read as complete
    assert not np.isnan(orb(range_minutes=30).prepare(first)["orb_high"].iloc[0])
