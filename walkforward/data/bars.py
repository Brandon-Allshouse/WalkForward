"""Bar schema shared by every data source, the cache and the engine (SPEC §3.4).

A bars frame has a `[timestamp, symbol]` MultiIndex (timestamp = bar start, UTC,
tz-aware) and float columns `open, high, low, close, volume, vwap, trade_count`.
Daily bars are stamped at midnight America/New_York of their session, in UTC.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from enum import StrEnum
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")
BAR_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "volume", "vwap", "trade_count")
PRICE_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "vwap")
INDEX_NAMES: tuple[str, str] = ("timestamp", "symbol")


class Timeframe(StrEnum):
    """Bar sizes supported by the cache (Alpaca's names)."""

    MIN1 = "1Min"
    MIN5 = "5Min"
    MIN15 = "15Min"
    HOUR1 = "1Hour"
    DAY1 = "1Day"

    @property
    def is_intraday(self) -> bool:
        return self is not Timeframe.DAY1

    @property
    def minutes(self) -> int:
        """Bar length in minutes (a regular session's 390 for daily)."""
        return {"1Min": 1, "5Min": 5, "15Min": 15, "1Hour": 60, "1Day": 390}[self.value]

    @property
    def length(self) -> pd.Timedelta:
        """Spacing between consecutive bars' timestamps (a day for daily bars)."""
        return pd.Timedelta(days=1) if self is Timeframe.DAY1 else pd.Timedelta(minutes=self.minutes)


class Feed(StrEnum):
    """Where bars come from. Features declare their feed (§3.5)."""

    SIP = "sip"  # full market, historical (free plan: older than 15 minutes)
    IEX = "iex"  # single exchange; the free real-time feed
    YFINANCE = "yfinance"  # daily fallback; split-adjusted closes, not raw


def empty_bars() -> pd.DataFrame:
    """A correctly typed bars frame with no rows."""
    index = pd.MultiIndex.from_arrays(
        [pd.DatetimeIndex([], tz="UTC"), pd.Index([], dtype=object)], names=list(INDEX_NAMES)
    )
    return pd.DataFrame({c: pd.Series([], dtype="float64") for c in BAR_COLUMNS}, index=index)


def normalize_bars(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce a bars frame to the schema: columns, float dtypes, UTC index, sorted, deduplicated.

    Missing `vwap`/`trade_count` become NaN. On duplicate `(timestamp, symbol)` the last row wins.
    """
    if df.empty:
        return empty_bars()
    if list(df.index.names) != list(INDEX_NAMES):
        raise ValueError(f"bars index must be {INDEX_NAMES}, got {df.index.names}")
    out = df.copy()
    for col in BAR_COLUMNS:
        if col not in out.columns:
            out[col] = np.nan
    out = out[list(BAR_COLUMNS)].astype("float64")
    ts = pd.DatetimeIndex(out.index.get_level_values("timestamp"))
    ts = ts.tz_localize("UTC") if ts.tz is None else ts.tz_convert("UTC")
    symbols = pd.Index(out.index.get_level_values("symbol").astype(str), dtype=object)
    out.index = pd.MultiIndex.from_arrays([ts.as_unit("ns"), symbols], names=list(INDEX_NAMES))
    out = out[~out.index.duplicated(keep="last")]
    return out.sort_index()


def session_dates(timestamps: pd.DatetimeIndex) -> pd.Index:
    """The New York calendar date (= session) of each bar timestamp."""
    # many symbols share a timestamp, and making date objects is slow
    codes, unique = pd.factorize(timestamps, use_na_sentinel=False)
    return pd.Index(pd.DatetimeIndex(unique).tz_convert(NY).date[codes], dtype=object)


_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()
_NS_PER_DAY = 86_400 * 10**9


def session_ordinals(timestamps: pd.DatetimeIndex) -> np.ndarray:
    """Like `session_dates`, as `date.toordinal()` integers (vectorized: no Python date objects)."""
    local = timestamps.tz_convert(NY).tz_localize(None).as_unit("ns").asi8
    out: np.ndarray = local // _NS_PER_DAY + _EPOCH_ORDINAL
    return out


def daily_timestamp(session: date) -> pd.Timestamp:
    """The UTC timestamp a daily bar for `session` is stamped with (midnight New York)."""
    return pd.Timestamp(session.year, session.month, session.day, tz=NY).tz_convert("UTC").as_unit("ns")


def bars_for(df: pd.DataFrame, symbols: Iterable[str]) -> pd.DataFrame:
    """Rows of `df` for the given symbols."""
    wanted = set(symbols)
    mask = df.index.get_level_values("symbol").isin(wanted)
    return df[mask]
