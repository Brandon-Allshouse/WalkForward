"""yfinance daily-bar fallback (SPEC §3.1). Daily only; unofficial and may rate-limit.

Caveat: Yahoo's `Close` (with `auto_adjust=False`) is already split-adjusted, so
this feed is not raw. It is stored as its own dataset (`yfinance/1Day`) and is
never mixed with Alpaca data.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from walkforward.data.bars import Feed, Timeframe, daily_timestamp, empty_bars, normalize_bars
from walkforward.data.sources.base import SourceError

Downloader = Callable[..., pd.DataFrame]

_FIELDS = {"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"}


def _default_downloader(**kwargs: Any) -> pd.DataFrame:  # pragma: no cover - network
    import yfinance  # noqa: PLC0415 - optional at runtime; imported only when used

    result: pd.DataFrame = yfinance.download(**kwargs)
    return result


class YFinanceBarSource:
    """Daily bars via `yfinance.download` (injectable for tests)."""

    name = "yfinance"
    feed = Feed.YFINANCE

    def __init__(self, downloader: Downloader | None = None) -> None:
        self._download = downloader or _default_downloader
        self.calls = 0

    def fetch_bars(
        self, symbols: Sequence[str], start: datetime, end: datetime, timeframe: Timeframe
    ) -> pd.DataFrame:
        if timeframe is not Timeframe.DAY1:
            raise SourceError("yfinance fallback serves daily bars only")
        if not symbols:
            return empty_bars()
        self.calls += 1
        raw = self._download(
            tickers=list(symbols),
            start=pd.Timestamp(start).tz_convert("America/New_York").date().isoformat(),
            end=(pd.Timestamp(end).tz_convert("America/New_York") + timedelta(days=1)).date().isoformat(),
            interval="1d",
            auto_adjust=False,
            actions=False,
            progress=False,
            group_by="ticker",
            threads=False,
        )
        if raw is None or raw.empty:
            return empty_bars()
        frames = []
        for symbol in symbols:
            if isinstance(raw.columns, pd.MultiIndex):
                if symbol not in raw.columns.get_level_values(0):
                    continue
                sub = pd.DataFrame(raw[symbol])
            else:
                sub = raw
            sub = sub.rename(columns=_FIELDS)[list(_FIELDS.values())].dropna(
                subset=["open", "high", "low", "close"], how="all"
            )
            if sub.empty:
                continue
            stamps = pd.DatetimeIndex([daily_timestamp(pd.Timestamp(d).date()) for d in sub.index])
            sub = sub.set_axis(
                pd.MultiIndex.from_arrays([stamps, [symbol] * len(sub)], names=["timestamp", "symbol"])
            )
            frames.append(sub)
        if not frames:
            return empty_bars()
        df = normalize_bars(pd.concat(frames))
        ts = df.index.get_level_values("timestamp")
        return df[(ts >= pd.Timestamp(start)) & (ts < pd.Timestamp(end))]
