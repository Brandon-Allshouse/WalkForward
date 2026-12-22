"""End-of-day momentum on big-move days (journal 2026-12-21-big-move-close).

Leveraged and inverse ETFs rebalance near the close in the direction of the day's move, by an amount
proportional to it. On the bar whose next bar starts `entry_minutes_before_close` before the close, the
day's move is measured from the previous session's last close to that bar's close, in units of the
trailing standard deviation of daily returns (`vol_sessions` returns ending the session before). Above
`threshold` buy; below `-threshold` sell short (with `allow_short` and shorting enabled); in between do
nothing. Entry timing, sizing, the one-entry rule and the exit (the engine's intraday flatten) are
`IntradayMomentum`'s; only the signal differs.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.data.calendar import MarketCalendar
from walkforward.strategies.base import (
    StrategyEnv,
    StrategyParams,
    adjusted_close,
    bar_length,
    session_of,
)
from walkforward.strategies.intraday_momentum import NS_PER_MINUTE, SIGNAL, IntradayMomentum


class BigMoveMomentumParams(StrategyParams):
    vol_sessions: int = Field(default=20, ge=2, le=250)
    threshold: float = Field(default=1.0, ge=0)  # trailing daily standard deviations
    entry_minutes_before_close: int = Field(default=30, ge=2, le=120)
    weight: float = Field(default=0.10, gt=0, le=1)
    allow_short: bool = False


def _cutoffs(bars: pd.DataFrame, calendar: MarketCalendar, minutes: int) -> tuple[np.ndarray, np.ndarray]:
    """Each bar's end and its session's close - `minutes`, as UTC nanoseconds."""
    start = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).as_unit("ns").asi8
    sessions = session_of(bars).to_numpy()
    closes = {d: calendar.open_close(d)[1].value for d in pd.unique(sessions)}
    cut = np.array([closes[d] for d in sessions], dtype=np.int64) - minutes * NS_PER_MINUTE
    return start + bar_length(bars).value, cut


def session_moves(
    bars: pd.DataFrame, calendar: MarketCalendar, minutes: int, vol_sessions: int
) -> pd.DataFrame:
    """Per (symbol, session): `move`, the adjusted return from the previous session's last close to the
    close of the last bar ending by the close - `minutes`; and `sigma`, the standard deviation (ddof 1) of
    the `vol_sessions` daily close-to-close returns ending the previous session. NaN without the history."""
    end, cut = _cutoffs(bars, calendar, minutes)
    close = adjusted_close(bars)
    key = [bars.index.get_level_values("symbol").to_numpy(), session_of(bars).to_numpy()]
    last = close.groupby(key).last()
    price = close.where(end <= cut).groupby(key).last()
    prev = last.groupby(level=0).shift(1)
    daily = last / prev - 1
    sigma = daily.groupby(level=0).transform(lambda x: x.rolling(vol_sessions).std().shift(1))
    out = pd.DataFrame({"move": price / prev - 1, "sigma": sigma})
    out.index.names = ["symbol", "session"]
    return out


def scaled_move(bars: pd.DataFrame, calendar: MarketCalendar, minutes: int, vol_sessions: int) -> pd.Series:
    """`move / sigma` on bars ending at or after the close - `minutes`, NaN before (causal per bar)."""
    end, cut = _cutoffs(bars, calendar, minutes)
    moves = session_moves(bars, calendar, minutes, vol_sessions)
    rows = pd.MultiIndex.from_arrays(
        [bars.index.get_level_values("symbol"), pd.Index(session_of(bars).to_numpy())]
    )
    sigma = moves["sigma"].where(moves["sigma"] > 0)
    out = pd.Series((moves["move"] / sigma).reindex(rows).to_numpy(), index=bars.index, name=SIGNAL)
    return out.where(end >= cut)


class BigMoveMomentum(IntradayMomentum):
    name = "big_move_momentum"
    params_model = BigMoveMomentumParams  # type: ignore[assignment]
    p: BigMoveMomentumParams  # type: ignore[assignment]

    def __init__(self, params: BigMoveMomentumParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)  # type: ignore[arg-type]

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        self.bar = bar_length(bars, self.env.bar)
        if self.bar >= pd.Timedelta(days=1):
            raise ValueError("big_move_momentum needs intraday bars")
        calendar = self.env.calendar or MarketCalendar()
        p = self.p
        return scaled_move(bars, calendar, p.entry_minutes_before_close, p.vol_sessions).to_frame()
