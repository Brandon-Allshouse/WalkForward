"""Live bar polling: only complete regular-hours bars of the session, batched requests."""

from __future__ import annotations

from datetime import date

import pandas as pd

from tests.data.conftest import CAL, FakeBarSource, minute_bars
from walkforward.config import PaperConfig
from walkforward.data.bars import Feed
from walkforward.data.live_bars import LiveBars

DAY = date(2027, 1, 5)


def source() -> FakeBarSource:
    return FakeBarSource(pd.concat([minute_bars("SPY", DAY), minute_bars("QQQ", DAY)]), Feed.IEX)


def test_only_complete_bars_up_to_now() -> None:
    open_, _ = CAL.open_close(DAY)
    live = LiveBars(source(), CAL, lag_seconds=5)
    # 10 minutes and 3 seconds in: bars 09:30..09:38 are complete (+5 s lag); 09:39 just ended 3 s ago.
    now = (open_ + pd.Timedelta(minutes=10, seconds=3)).to_pydatetime()
    bars = live.session_bars(["SPY", "QQQ"], DAY, now)
    ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).unique()
    assert len(ts) == 9
    assert ts[-1] == open_ + pd.Timedelta(minutes=8)


def test_the_earliest_poll_second_allowed_finds_the_bar_that_just_ended() -> None:
    open_, _ = CAL.open_close(DAY)
    second = PaperConfig.model_json_schema()["properties"]["poll_second"]["minimum"]
    now = (open_ + pd.Timedelta(minutes=10, seconds=second)).to_pydatetime()
    bars = LiveBars(source(), CAL).session_bars(["SPY"], DAY, now)
    assert bars.index.get_level_values("timestamp").max() == open_ + pd.Timedelta(minutes=9)


def test_before_open_holidays_and_empty() -> None:
    open_, close = CAL.open_close(DAY)
    live = LiveBars(source(), CAL)
    assert live.session_bars(["SPY"], DAY, open_.to_pydatetime()).empty
    assert live.session_bars([], DAY, close.to_pydatetime()).empty
    assert live.session_bars(["SPY"], date(2027, 1, 1), close.to_pydatetime()).empty  # holiday
    assert live.session_bars(["XXX"], DAY, close.to_pydatetime()).empty
    after = live.session_bars(["SPY"], DAY, (close + pd.Timedelta(hours=2)).to_pydatetime())
    assert len(after) == 390


def test_since_leaves_out_earlier_bars_only() -> None:
    open_, _ = CAL.open_close(DAY)
    src = source()
    live = LiveBars(src, CAL)
    now = (open_ + pd.Timedelta(minutes=30, seconds=10)).to_pydatetime()
    whole = live.session_bars(["SPY", "QQQ"], DAY, now)
    assert src.requests[-1][1] == open_.to_pydatetime()  # default: the whole session, as the runner asks
    since = open_ + pd.Timedelta(minutes=25)
    part = live.session_bars(["SPY", "QQQ"], DAY, now, since=since)
    assert len(part) == 10  # minutes 25-29 of both
    pd.testing.assert_frame_equal(part, whole[whole.index.get_level_values("timestamp") >= since])
    early = live.session_bars(["SPY", "QQQ"], DAY, now, since=open_ - pd.Timedelta(days=1))
    pd.testing.assert_frame_equal(early, whole)


def test_batches_symbols() -> None:
    src = source()
    _, close = CAL.open_close(DAY)
    live = LiveBars(src, CAL, symbols_per_request=1)
    bars = live.session_bars(["SPY", "QQQ"], DAY, (close + pd.Timedelta(minutes=1)).to_pydatetime())
    assert src.calls == 2
    assert len(bars) == 780
    assert bars.index.is_monotonic_increasing
