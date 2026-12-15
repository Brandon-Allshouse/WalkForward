"""NYSE trading calendar: sessions, holidays, half-days, open/close times (SPEC §3.4).

Backed by `pandas_market_calendars` (offline). Timestamps are UTC; dates are
New York session dates. Half-days (e.g. 13:00 closes) come from the calendar,
never from hard-coded times.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import date, datetime, timedelta
from functools import cached_property

import pandas as pd
import pandas_market_calendars as mcal

from walkforward.data.bars import NY, Timeframe

_SCHEDULE_START = "2000-01-01"
_SCHEDULE_END = "2040-12-31"
_REGULAR_SESSION_MINUTES = 390


class MarketCalendar:
    """Trading sessions for one exchange calendar (default NYSE)."""

    def __init__(self, name: str = "XNYS") -> None:
        self.name = name

    @cached_property
    def _schedule(self) -> pd.DataFrame:
        sched = mcal.get_calendar(self.name).schedule(_SCHEDULE_START, _SCHEDULE_END)
        out = pd.DataFrame(
            {
                "market_open": pd.DatetimeIndex(sched["market_open"]).as_unit("ns"),
                "market_close": pd.DatetimeIndex(sched["market_close"]).as_unit("ns"),
            },
            index=pd.Index([d.date() for d in sched.index], dtype=object, name="session"),
        )
        minutes = (out["market_close"] - out["market_open"]).dt.total_seconds() / 60
        out["half_day"] = minutes < _REGULAR_SESSION_MINUTES
        return out

    @cached_property
    def _sessions(self) -> list[date]:
        return list(self._schedule.index)

    def _check(self, d: date) -> None:
        if not (date.fromisoformat(_SCHEDULE_START) <= d <= date.fromisoformat(_SCHEDULE_END)):
            raise ValueError(f"{d} is outside the calendar range {_SCHEDULE_START}..{_SCHEDULE_END}")

    def sessions(self, start: date, end: date) -> list[date]:
        """Trading days in `[start, end]` (inclusive)."""
        self._check(start)
        self._check(end)
        return self._sessions[bisect_left(self._sessions, start) : bisect_right(self._sessions, end)]

    def is_session(self, d: date) -> bool:
        return d in self._schedule.index

    def open_close(self, d: date) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Regular-hours open and close of session `d`, in UTC."""
        if not self.is_session(d):
            raise ValueError(f"{d} is not a trading day")
        open_: pd.Timestamp = self._schedule["market_open"][d]
        close: pd.Timestamp = self._schedule["market_close"][d]
        return open_, close

    def is_half_day(self, d: date) -> bool:
        return self.is_session(d) and bool(self._schedule["half_day"][d])

    def previous_session(self, d: date) -> date:
        """The last trading day strictly before `d`."""
        self._check(d)
        i = bisect_left(self._sessions, d)
        if i == 0:
            raise ValueError(f"no session before {d}")
        return self._sessions[i - 1]

    def next_session(self, d: date) -> date:
        """The first trading day strictly after `d`."""
        self._check(d)
        i = bisect_right(self._sessions, d)
        if i == len(self._sessions):
            raise ValueError(f"no session after {d}")
        return self._sessions[i]

    def offset_sessions(self, d: date, n: int) -> date:
        """The session `n` trading days after `d` (negative: before). `d` itself need not be a session."""
        if n == 0:
            raise ValueError("n must be non-zero")
        self._check(d)
        i = bisect_right(self._sessions, d) + n - 1 if n > 0 else bisect_left(self._sessions, d) + n
        if not (0 <= i < len(self._sessions)):
            raise ValueError(f"offset {n} from {d} leaves the calendar range")
        return self._sessions[i]

    def bar_starts(self, d: date, timeframe: Timeframe) -> pd.DatetimeIndex:
        """Expected regular-hours bar start times for session `d` (UTC). Daily: one bar at midnight NY."""
        if timeframe is Timeframe.DAY1:
            if not self.is_session(d):
                raise ValueError(f"{d} is not a trading day")
            return (
                pd.DatetimeIndex([pd.Timestamp(d.year, d.month, d.day, tz=NY)])
                .tz_convert("UTC")
                .as_unit("ns")
            )
        open_, close = self.open_close(d)
        step = timedelta(minutes=timeframe.minutes)
        return pd.date_range(open_, close - step, freq=step, unit="ns")

    def last_complete_session(self, now: datetime, delay: timedelta) -> date | None:
        """The latest session whose close is at least `delay` before `now` (data for it is final)."""
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        cutoff = pd.Timestamp(now).tz_convert("UTC")
        closes = self._schedule["market_close"]
        done = closes[closes + delay <= cutoff]
        return None if done.empty else done.index[-1]

    def is_regular_hours(self, timestamps: pd.DatetimeIndex) -> pd.Series:
        """Boolean mask: is each timestamp within its session's regular hours `[open, close)`?"""
        ts = timestamps.tz_convert("UTC")
        days = [t.date() for t in ts.tz_convert(NY)]
        sched = self._schedule.reindex(days)
        opens = pd.DatetimeIndex(sched["market_open"])
        closes = pd.DatetimeIndex(sched["market_close"])
        inside = (ts >= opens) & (ts < closes)  # NaT for non-sessions compares False
        return pd.Series(inside, index=timestamps, dtype=bool)
