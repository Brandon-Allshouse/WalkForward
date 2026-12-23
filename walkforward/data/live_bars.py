"""Today's bars so far, polled over REST for the live runner (SPEC §3.5, §8.2).

The free plan allows one market-data websocket per account and the collector owns it, so the
runner polls `/v2/stocks/bars` (IEX feed) once a minute, at `paper.poll_second`: one batched call returns
every bar of the session so far for up to `symbols_per_request` symbols. Only *complete* bars are
returned (the bar's minute has ended, plus a small lag for the feed to publish it), inside regular
hours, in the same normalized format as the historical cache, so live and historical features come
from the same code (parity checked daily).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta

import pandas as pd

from walkforward.data.bars import Timeframe, empty_bars
from walkforward.data.calendar import MarketCalendar
from walkforward.data.sources.base import BarSource


class LiveBars:
    def __init__(
        self,
        source: BarSource,
        calendar: MarketCalendar,
        *,
        lag_seconds: float = 5.0,
        symbols_per_request: int = 100,
    ) -> None:
        self.source = source
        self.calendar = calendar
        self.lag = timedelta(seconds=lag_seconds)
        self.symbols_per_request = symbols_per_request

    def session_bars(
        self,
        symbols: Sequence[str],
        session: date,
        now: datetime,
        timeframe: Timeframe = Timeframe.MIN1,
        *,
        since: pd.Timestamp | None = None,
    ) -> pd.DataFrame:
        """Complete regular-hours bars of `session` up to `now`, indexed `[timestamp, symbol]`.

        `since` leaves out bars that start earlier (default: from the open).
        """
        if not symbols or not self.calendar.is_session(session):
            return empty_bars()
        open_, close = self.calendar.open_close(session)
        end = min(pd.Timestamp(now), close)
        if end <= open_:
            return empty_bars()
        start = open_ if since is None else max(open_, since)
        parts = []
        for i in range(0, len(symbols), self.symbols_per_request):
            chunk = list(symbols[i : i + self.symbols_per_request])
            parts.append(self.source.fetch_bars(chunk, start.to_pydatetime(), end.to_pydatetime(), timeframe))
        bars = pd.concat(parts) if len(parts) > 1 else parts[0]
        if bars.empty:
            return bars
        ts = pd.DatetimeIndex(bars.index.get_level_values("timestamp"))
        bar_end = ts + pd.Timedelta(minutes=timeframe.minutes)
        complete = (bar_end <= pd.Timestamp(now) - self.lag) & (ts >= open_) & (ts < close)
        return bars[complete].sort_index()
