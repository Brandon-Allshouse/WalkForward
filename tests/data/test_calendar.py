"""Tests for the market calendar: holidays, half-days, offsets and regular hours."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest

from walkforward.data.bars import Timeframe
from walkforward.data.calendar import MarketCalendar

THANKSGIVING = date(2024, 11, 28)
BLACK_FRIDAY = date(2024, 11, 29)  # half-day, 13:00 ET close


def test_sessions_skip_weekends_and_holidays(calendar: MarketCalendar) -> None:
    days = calendar.sessions(date(2024, 11, 25), date(2024, 12, 2))
    assert days == [
        date(2024, 11, 25),
        date(2024, 11, 26),
        date(2024, 11, 27),
        BLACK_FRIDAY,
        date(2024, 12, 2),
    ]
    assert not calendar.is_session(THANKSGIVING)
    assert not calendar.is_session(date(2025, 1, 9))  # national day of mourning closure


def test_half_day(calendar: MarketCalendar) -> None:
    assert calendar.is_half_day(BLACK_FRIDAY)
    assert not calendar.is_half_day(date(2024, 11, 27))
    assert not calendar.is_half_day(THANKSGIVING)
    open_, close = calendar.open_close(BLACK_FRIDAY)
    assert open_ == pd.Timestamp("2024-11-29 14:30", tz="UTC")
    assert close == pd.Timestamp("2024-11-29 18:00", tz="UTC")


def test_open_close_rejects_holiday(calendar: MarketCalendar) -> None:
    with pytest.raises(ValueError, match="not a trading day"):
        calendar.open_close(THANKSGIVING)


def test_out_of_range(calendar: MarketCalendar) -> None:
    with pytest.raises(ValueError, match="outside"):
        calendar.sessions(date(1990, 1, 1), date(1990, 2, 1))


def test_previous_next_and_offsets(calendar: MarketCalendar) -> None:
    assert calendar.previous_session(BLACK_FRIDAY) == date(2024, 11, 27)
    assert calendar.previous_session(THANKSGIVING) == date(2024, 11, 27)
    assert calendar.next_session(date(2024, 11, 27)) == BLACK_FRIDAY
    assert calendar.next_session(THANKSGIVING) == BLACK_FRIDAY
    assert calendar.offset_sessions(date(2024, 11, 27), 1) == BLACK_FRIDAY
    assert calendar.offset_sessions(date(2024, 11, 27), 2) == date(2024, 12, 2)
    assert calendar.offset_sessions(BLACK_FRIDAY, -2) == date(2024, 11, 26)
    assert calendar.offset_sessions(THANKSGIVING, -1) == date(2024, 11, 27)
    with pytest.raises(ValueError, match="non-zero"):
        calendar.offset_sessions(BLACK_FRIDAY, 0)


def test_calendar_edges() -> None:
    cal = MarketCalendar()
    first = cal.sessions(date(2000, 1, 1), date(2000, 1, 10))[0]
    last = cal.sessions(date(2040, 12, 20), date(2040, 12, 31))[-1]
    with pytest.raises(ValueError, match="no session before"):
        cal.previous_session(first)
    with pytest.raises(ValueError, match="no session after"):
        cal.next_session(last)
    with pytest.raises(ValueError, match="leaves the calendar"):
        cal.offset_sessions(first, -1)


def test_bar_starts_full_and_half_day(calendar: MarketCalendar) -> None:
    full = calendar.bar_starts(date(2024, 11, 27), Timeframe.MIN1)
    assert len(full) == 390
    assert full[0] == pd.Timestamp("2024-11-27 14:30", tz="UTC")
    assert full[-1] == pd.Timestamp("2024-11-27 20:59", tz="UTC")
    assert len(calendar.bar_starts(BLACK_FRIDAY, Timeframe.MIN1)) == 210
    assert len(calendar.bar_starts(BLACK_FRIDAY, Timeframe.MIN15)) == 14
    assert len(calendar.bar_starts(date(2024, 11, 27), Timeframe.HOUR1)) == 6  # 14:30..19:30 start


def test_bar_starts_daily(calendar: MarketCalendar) -> None:
    (only,) = calendar.bar_starts(BLACK_FRIDAY, Timeframe.DAY1)
    assert only == pd.Timestamp("2024-11-29 05:00", tz="UTC")
    with pytest.raises(ValueError, match="not a trading day"):
        calendar.bar_starts(THANKSGIVING, Timeframe.DAY1)


def test_last_complete_session(calendar: MarketCalendar) -> None:
    delay = timedelta(minutes=16)
    # Half-day closes 18:00 UTC: final from 18:16.
    assert calendar.last_complete_session(datetime(2024, 11, 29, 18, 15, tzinfo=UTC), delay) == date(
        2024, 11, 27
    )
    assert calendar.last_complete_session(datetime(2024, 11, 29, 18, 16, tzinfo=UTC), delay) == BLACK_FRIDAY
    assert calendar.last_complete_session(datetime(1999, 1, 1, tzinfo=UTC), delay) is None
    with pytest.raises(ValueError, match="timezone-aware"):
        calendar.last_complete_session(datetime(2024, 11, 29), delay)


def test_is_regular_hours(calendar: MarketCalendar) -> None:
    ts = pd.DatetimeIndex(
        [
            "2024-11-29 14:29",  # pre-market
            "2024-11-29 14:30",  # open
            "2024-11-29 17:59",  # last half-day minute
            "2024-11-29 18:00",  # half-day close
            "2024-11-28 15:00",  # holiday
        ],
        tz="UTC",
    )
    assert calendar.is_regular_hours(ts).tolist() == [False, True, True, False, False]
