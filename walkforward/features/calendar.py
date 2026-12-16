"""Family M: calendar: time patterns (SPEC §6.2). Half-days come from the exchange calendar."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.calendar import MarketCalendar
from walkforward.features.base import NY, Family, Kind, SymbolFrame
from walkforward.features.registry import register

M, INTRA = Family.CALENDAR, Kind.INTRADAY
_CAL = MarketCalendar()


def _sessions(f: SymbolFrame) -> pd.Series:
    return f.cached(
        "session_dates", lambda: pd.Series([date.fromordinal(int(o)) for o in f.session], index=f.index)
    )


@register("minute_of_session", M, INTRA, "0")
def minute_of_session(f: SymbolFrame) -> pd.Series:
    """Minutes since the open (0 = the first bar)."""
    return f.col("minute").astype(float)


@register("minutes_to_close", M, INTRA, "0")
def minutes_to_close(f: SymbolFrame) -> pd.Series:
    """Minutes from the end of this bar to the session's close (half-days included)."""
    closes = {d: _CAL.open_close(d)[1] for d in set(_sessions(f))}
    close_ts = pd.DatetimeIndex([closes[d] for d in _sessions(f)])
    bar_end = pd.DatetimeIndex(f.index) + pd.Timedelta(minutes=1)
    return pd.Series((close_ts - bar_end).total_seconds() / 60, index=f.index)


@register("day_of_week", M, INTRA, "0")
def day_of_week(f: SymbolFrame) -> pd.Series:
    """Day of the week (0 = Monday)."""
    return pd.Series(pd.DatetimeIndex(f.index).tz_convert(NY).day_of_week.astype(float), index=f.index)


@register("month_turn", M, INTRA, "0")
def month_turn(f: SymbolFrame) -> pd.Series:
    """1 in the last 2 and first 3 sessions of a month (turn-of-month effect), else 0."""
    out = {}
    for d in set(_sessions(f)):
        nxt = _CAL.next_session(_CAL.next_session(d))
        prev = _CAL.offset_sessions(d, -3)
        out[d] = float(nxt.month != d.month or prev.month != d.month)
    return pd.Series([out[d] for d in _sessions(f)], index=f.index)


@register("half_day", M, INTRA, "0")
def half_day(f: SymbolFrame) -> pd.Series:
    """1 on early-close sessions."""
    flags = {d: float(_CAL.is_half_day(d)) for d in set(_sessions(f))}
    return pd.Series(np.array([flags[d] for d in _sessions(f)]), index=f.index)
