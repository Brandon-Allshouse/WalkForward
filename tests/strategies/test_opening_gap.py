"""Opening gap: the event rule, entries, stop, gap-fill target, time exit, position and cash-account limits,
and causality (truncation)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import numpy as np
import pandas as pd
import pytest

from tests.engine.conftest import CAL, bars_from, sessions
from tests.strategies.conftest import assert_causal
from walkforward.data.bars import Timeframe
from walkforward.engine.backtest import Backtest
from walkforward.strategies.base import StrategyEnv
from walkforward.strategies.opening_gap import OpeningGap, OpeningGapParams

D = sessions(date(2024, 1, 2), 3)
NY = "America/New_York"
VOLUME = 1e6  # per bar: a 15-minute window trades 15e6


def gap_up(i: int) -> float:
    """Window (bars 0-14) around 100 with a 101 high at bar 5; breakout close 102 at bar 40; dip to 99 at 60."""
    if i < 15:
        return 101.0 if i == 5 else 100.0
    if i < 40:
        return 100.5
    if i == 40:
        return 102.0
    if i < 60:
        return 102.5
    return 99.0 if i == 60 else 102.5


def session_bars(day: date, fn: Callable[[int], float] = gap_up, symbol: str = "X", prev_close: float = 95.0,
                 rvol_base: float = 5e6) -> pd.DataFrame:  # fmt: skip
    starts = list(CAL.bar_starts(day, Timeframe.MIN1))
    px = [fn(i) for i in range(len(starts))]
    bars = bars_from(symbol, starts, px, px, volume=VOLUME)
    return bars.assign(prev_close=prev_close, rvol_base=rvol_base)


def og(**kw: object) -> OpeningGap:
    return OpeningGap(
        OpeningGapParams.model_validate(kw), StrategyEnv(calendar=CAL, bar=Timeframe.MIN1.length)
    )


def test_prepare_gap_and_go() -> None:
    f = og().prepare(session_bars(D[0]))
    assert f["og_stop"].iloc[:14].isna().all()  # the window completes at bar 14's close
    assert f["og_stop"].iloc[14] == 100.0
    assert f["og_target"].iloc[14] == 95.0
    assert np.flatnonzero(f["og_signal"].to_numpy()).tolist() == [40]  # first close above the 101 range high


def test_the_event_needs_gap_volume_and_direction() -> None:
    assert og().prepare(session_bars(D[0], prev_close=98.0))["og_signal"].sum() == 0  # gap +2.0% < 3%
    assert og(min_gap=0.02).prepare(session_bars(D[0], prev_close=98.0))["og_signal"].sum() == 1
    assert og().prepare(session_bars(D[0], rvol_base=1e7))["og_signal"].sum() == 0  # rvol 1.5 < 2
    assert og().prepare(session_bars(D[0], rvol_base=np.nan))["og_signal"].sum() == 0  # no volume history
    assert og(direction="down").prepare(session_bars(D[0]))["og_signal"].sum() == 0  # it gapped up
    late = session_bars(D[0], lambda i: 100.0 if i < 340 else 105.0)  # breaks out at 15:10
    assert og(last_entry_minutes_before_close=60).prepare(late)["og_signal"].sum() == 0
    assert og(last_entry_minutes_before_close=30).prepare(late)["og_signal"].sum() == 1


def test_window_bars_never_trigger() -> None:
    """A close above the range inside the window isn't an entry: the event is only known at its end."""
    early = session_bars(D[0], lambda i: 100.0 + i * 0.1)  # rising through the window and after
    f = og(minutes=15).prepare(early)
    assert np.flatnonzero(f["og_signal"].to_numpy()).tolist() == [15]  # the first bar after the window


def test_backtest_entry_and_stop() -> None:
    r = Backtest(og(), session_bars(D[0])).run()
    entry, stop = r.portfolio.fills
    assert entry.timestamp.tz_convert(NY).strftime("%H:%M") == "10:11"  # the bar after the 10:10 signal
    assert entry.quantity == 98  # floor(10% of $100k / 102)
    assert stop.timestamp.tz_convert(NY).strftime("%H:%M") == "10:30"  # bar 60 trades below the 100 stop
    assert stop.side.value == "sell"
    assert r.forced_exits.empty


def test_time_exit_without_a_stop() -> None:
    r = Backtest(og(stop="none"), session_bars(D[0])).run()
    _, exit_ = r.portfolio.fills
    assert exit_.timestamp.tz_convert(NY).strftime("%H:%M") == "15:51"  # sent at 15:50
    assert r.forced_exits.empty


def reversal(i: int) -> float:
    """Gap down to ~100 (window high 101), reclaim at bar 40 (102), fills the 105 gap at bar 80."""
    if i < 15:
        return 101.0 if i == 5 else 100.0
    if i < 40:
        return 100.5
    if i < 80:
        return 102.0 + (i - 40) * 0.01
    return 106.0


def test_gap_reversal_with_gap_fill_target() -> None:
    bars = session_bars(D[0], reversal, prev_close=105.0)  # gap -4.8%
    f = og(direction="down").prepare(bars)
    assert np.flatnonzero(f["og_signal"].to_numpy()).tolist() == [40]
    r = Backtest(og(direction="down", target="prev_close"), bars).run()
    entry, exit_ = r.portfolio.fills
    assert entry.side.value == "buy"
    assert exit_.timestamp.tz_convert(NY).strftime("%H:%M") == "10:51"  # the bar after 106 >= 105
    assert r.forced_exits.empty


def test_position_cap_and_cash_account_budget() -> None:
    two = pd.concat([session_bars(D[0], symbol="X"), session_bars(D[0], symbol="Y")]).sort_index()
    capped = Backtest(og(max_positions=1, stop="none"), two).run()
    assert {f.symbol for f in capped.portfolio.fills} == {"X"}  # the second symbol waits for a free slot
    budget = Backtest(og(weight=0.6, daily_budget=1.0, stop="none"), two).run()
    assert {f.symbol for f in budget.portfolio.fills} == {"X"}  # 60% + 60% > the day's settled cash
    roomy = Backtest(og(weight=0.4, daily_budget=1.0, stop="none"), two).run()
    assert {f.symbol for f in roomy.portfolio.fills} == {"X", "Y"}


def test_budget_resets_each_session() -> None:
    days = pd.concat([session_bars(D[0]), session_bars(D[1])]).sort_index()
    r = Backtest(og(weight=0.6, daily_budget=1.0, stop="none"), days).run()
    buys = [f for f in r.portfolio.fills if f.side.value == "buy"]
    assert [f.timestamp.tz_convert(NY).date() for f in buys] == [D[0], D[1]]


def test_features_are_causal() -> None:
    bars = pd.concat(
        [
            session_bars(D[0]),
            session_bars(D[1], lambda i: 100 + (i % 7) - 3, prev_close=90.0),
            session_bars(D[0], reversal, symbol="Y", prev_close=105.0),
        ]
    ).sort_index()
    assert_causal(og, bars, [5, 13, 14, 15, 40, 41, 389, 390, 420, 779])
    assert_causal(lambda: og(direction="down"), bars, [14, 40, 41, 389])


def test_validation_and_bounds() -> None:
    with pytest.raises(ValueError, match="gap-down reversals"):
        og(target="prev_close")
    with pytest.raises(ValueError, match="exit_minutes_before_close"):
        OpeningGapParams(exit_minutes_before_close=5)
    assert og(minutes=30, min_gap=0.04, min_rvol=3.0).event_bounds() == (30, 0.04, 3.0)
    with pytest.raises(ValueError, match="opening scan's context"):
        og().prepare(session_bars(D[0]).drop(columns=["rvol_base"]))


def with_reference(bars: pd.DataFrame, ref: float) -> pd.DataFrame:
    """The runner's `ref_gap`: on bars that start at or after the window's end (15 minutes), NaN before."""
    starts = pd.DatetimeIndex(bars.index.get_level_values("timestamp"))
    opens = pd.DatetimeIndex([CAL.open_close(d)[0] for d in starts.tz_convert(NY).date])
    return bars.assign(ref_gap=np.where(starts >= opens + pd.Timedelta(minutes=15), ref, np.nan))


def test_relative_gap_basis() -> None:
    """With a non-raw basis the rule selects on the gap net of the reference: +5.3% raw on a +4% sector
    morning is a +1.3% residual (no event at 3%); on a -1% sector morning it is +6.3%."""
    bars = session_bars(D[0])  # gap at the window's close: 100 / 95 - 1 = +5.3%
    assert og(gap_basis="sector").prepare(with_reference(bars, 0.04))["og_signal"].sum() == 0
    f = og(gap_basis="sector").prepare(with_reference(bars, -0.01))
    assert np.flatnonzero(f["og_signal"].to_numpy()).tolist() == [40]  # the same entry as raw
    pd.testing.assert_frame_equal(f, og().prepare(bars))
    # a raw gap below the threshold that is large against a falling market: +2.0% raw, -2% market
    small = with_reference(session_bars(D[0], prev_close=98.0), -0.02)
    assert og(gap_basis="market").prepare(small)["og_signal"].sum() == 1
    assert og().prepare(small)["og_signal"].sum() == 0
    # direction down: a residual gap-down
    rev = with_reference(session_bars(D[0], reversal, prev_close=100.0), 0.05)  # raw 0%, residual -5%
    assert og(gap_basis="sector", direction="down").prepare(rev)["og_signal"].sum() == 1
    assert og(gap_basis="sector_beta").event_gap_basis() == "sector_beta"
    assert og().event_gap_basis() == "raw"
    with pytest.raises(ValueError, match="ref_gap"):
        og(gap_basis="sector").prepare(bars)  # the runner didn't add the reference


def test_relative_features_are_causal() -> None:
    bars = pd.concat(
        [
            with_reference(session_bars(D[0]), -0.01),
            with_reference(session_bars(D[1], lambda i: 100 + (i % 7) - 3, prev_close=90.0), 0.02),
            with_reference(session_bars(D[0], reversal, symbol="Y", prev_close=105.0), 0.01),
        ]
    ).sort_index()
    assert_causal(lambda: og(gap_basis="sector"), bars, [5, 13, 14, 15, 40, 41, 389, 390, 420, 779])
    assert_causal(lambda: og(gap_basis="market", direction="down"), bars, [14, 15, 40, 41, 389])
