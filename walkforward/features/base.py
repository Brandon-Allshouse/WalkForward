"""Features: metadata and the per-symbol frames they are computed on (SPEC §6.2).

Two kinds of feature:

- **Symbol features** are computed on one symbol's own history: a function of a `SymbolFrame` that
  returns one value per bar. They must be causal: the value at a bar uses that bar and earlier ones
  only (checked for every feature by the truncation test). Computed on every bar, then sampled at
  the decision grid.
- **Cross-sectional features** are computed on the sampled panel at one decision time: ranks across
  the universe, returns relative to SPY, market breadth. They use only rows at the same timestamp.

Normalization is rolling or cross-sectional only, never with statistics of the whole dataset.

Intraday frames are reindexed to the complete regular-hours minute grid of each session (IEX bars
are sparse for quiet stocks): prices are carried forward within the session, volume and trade count
are zero for empty minutes, and `stale_minutes` counts minutes since the last real bar. Time-based
windows (15, 60 minutes) then mean what they say.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd

from walkforward.data.bars import Timeframe
from walkforward.data.calendar import MarketCalendar
from walkforward.strategies.base import ADJ_FACTOR

NY = "America/New_York"


class Family(StrEnum):
    PRICE_ACTION = "A"
    TREND = "B"
    MOMENTUM = "C"
    MEAN_REVERSION = "D"
    VOLATILITY = "E"
    VOLUME_FLOW = "F"
    MICROSTRUCTURE = "G"
    RELATIVE = "H"
    REGIME = "I"
    CROSS_ASSET = "J"
    POSITIONING = "K"
    NEWS_EVENTS = "L"
    CALENDAR = "M"
    OWN_EXECUTION = "N"


class Kind(StrEnum):
    INTRADAY = "intraday"  # minute bars, decisions during the session
    DAILY = "daily"  # daily bars, decisions at the close


@dataclass(frozen=True)
class FeatureSpec:
    """What the registry records about a feature (§6.2)."""

    name: str
    family: Family
    kind: Kind
    doc: str
    lookback: str  # e.g. "60min", "20d"
    source: str = "bars"
    feed: str = "same"  # computed from the dataset's own feed (IEX for intraday, SIP for daily)
    availability_lag: str = "0"  # bars are known at their close
    cost: str = "low"
    cross_sectional: bool = False


SymbolFn = Callable[["SymbolFrame"], pd.Series]
CrossFn = Callable[[pd.DataFrame], pd.Series]


@dataclass(frozen=True)
class Feature:
    spec: FeatureSpec
    symbol_fn: SymbolFn | None = None
    cross_fn: CrossFn | None = None
    requires: tuple[str, ...] = ()  # symbol features a cross-sectional feature reads from the panel

    @property
    def name(self) -> str:
        return self.spec.name


class SymbolFrame:
    """One symbol's bars on a regular grid, with the derived columns features share (cached)."""

    def __init__(self, df: pd.DataFrame, kind: Kind) -> None:
        self.df = df
        self.kind = kind
        self._cache: dict[str, pd.Series] = {}

    def __len__(self) -> int:
        return len(self.df)

    @property
    def index(self) -> pd.Index:
        return self.df.index

    def col(self, name: str) -> pd.Series:
        return self.df[name]

    def cached(self, key: str, fn: Callable[[], pd.Series]) -> pd.Series:
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    # Shared building blocks -------------------------------------------------------------
    @property
    def close(self) -> pd.Series:
        """Adjusted close (split/dividend factors as of the build date; returns are unaffected)."""
        return self.cached("close", lambda: self.df["close"] * self.df[ADJ_FACTOR])

    def adj(self, field: str) -> pd.Series:
        return self.cached(f"adj_{field}", lambda: self.df[field] * self.df[ADJ_FACTOR])

    @property
    def session(self) -> pd.Series:
        return self.df["session"]

    @property
    def dollar_volume(self) -> pd.Series:
        """Raw price x raw volume: split-invariant."""
        return self.cached("dollar_volume", lambda: self.df["close"] * self.df["volume"])

    def session_close(self) -> pd.Series:
        """Each session's last close (adjusted), indexed by session ordinal."""
        return self.cached(
            "session_close_tbl", lambda: self.close.groupby(self.df["session"].to_numpy()).last()
        )

    def prior_close(self, sessions_back: int = 1) -> pd.Series:
        """For each bar, the adjusted close `sessions_back` sessions before its own session."""

        def make() -> pd.Series:
            closes = self.session_close()
            shifted = closes.shift(sessions_back)
            return pd.Series(shifted.reindex(self.df["session"].to_numpy()).to_numpy(), index=self.df.index)

        return self.cached(f"prior_close_{sessions_back}", make)


def minute_grid(bars: pd.DataFrame, calendar: MarketCalendar) -> pd.DataFrame:
    """One symbol's raw minute bars (indexed by timestamp) on the full regular-hours grid of its sessions.

    Prices carry forward within a session (never across sessions), so a session's first minutes before
    its first trade stay NaN; volume and trade count are zero where there was no bar.
    """
    if bars.empty:
        return bars
    ts = pd.DatetimeIndex(bars.index)
    sessions = sorted(set(ts.tz_convert(NY).date))
    grids = [calendar.bar_starts(d, Timeframe.MIN1) for d in sessions if calendar.is_session(d)]
    full = pd.DatetimeIndex(np.concatenate([g.asi8 for g in grids]) if grids else [], tz="UTC").as_unit("ns")
    out = bars.reindex(full)
    had_bar = out["close"].notna()
    session = pd.Series(full.tz_convert(NY).date, index=full)
    out["session"] = np.array([d.toordinal() for d in session], dtype=np.int64)
    by = out.groupby("session", group_keys=False)
    for c in ("close", "vwap", ADJ_FACTOR):
        if c in out:
            out[c] = by[c].ffill()
    for c in ("open", "high", "low"):
        out[c] = out[c].fillna(out["close"])
    out["volume"] = out["volume"].fillna(0.0)
    out["trade_count"] = out["trade_count"].fillna(0.0)
    if ADJ_FACTOR in out:
        out[ADJ_FACTOR] = by[ADJ_FACTOR].bfill().fillna(1.0)
    last_bar = pd.Series(np.where(had_bar, np.arange(len(out)), np.nan), index=out.index)
    last_bar = last_bar.groupby(out["session"].to_numpy()).ffill()
    out["stale_minutes"] = np.arange(len(out)) - last_bar.to_numpy()
    out["minute"] = out.groupby("session").cumcount().to_numpy()
    return out


def daily_frame(bars: pd.DataFrame) -> pd.DataFrame:
    """One symbol's daily bars with the `session` ordinal column."""
    out = bars.copy()
    out["session"] = np.array(
        [d.toordinal() for d in pd.DatetimeIndex(out.index).tz_convert(NY).date], dtype=np.int64
    )
    out["stale_minutes"] = 0.0
    out["minute"] = 0
    return out


# Session-aware operations. Rolling over the continuous series, then masking bars whose window would
# reach into the previous session, is the same as a per-session rolling window and much faster.
def in_session_shift(frame: SymbolFrame, s: pd.Series, n: int) -> pd.Series:
    """`s` from `n` bars earlier in the same session (NaN if that is before the session's first bar)."""
    out = s.shift(n)
    return out.where(frame.col("minute").to_numpy() >= n)


def mask_window(frame: SymbolFrame, s: pd.Series, window: int) -> pd.Series:
    """Blank values whose `window`-bar lookback starts before the session's first bar."""
    return s.where(frame.col("minute").to_numpy() >= window - 1)


def session_first(frame: SymbolFrame, s: pd.Series) -> pd.Series:
    """The session's first non-missing value of `s`, from that bar on (causal: NaN before it)."""
    sess = frame.session.to_numpy()
    valid = s.notna()
    first = valid & (valid.astype(int).groupby(sess).cumsum() == 1)
    return s.where(first).groupby(sess).ffill()


def session_cum(frame: SymbolFrame, s: pd.Series, how: str) -> pd.Series:
    """Running sum / max / min of `s` within each session."""
    g = s.groupby(frame.session.to_numpy())
    out: pd.Series = getattr(g, f"cum{how}")()
    return out


def per_session(frame: SymbolFrame, table: pd.Series) -> pd.Series:
    """Broadcast a per-session value (indexed by session ordinal) to every bar of that session."""
    return pd.Series(table.reindex(frame.session.to_numpy()).to_numpy(), index=frame.index)


def safe_div(a: pd.Series, b: pd.Series) -> pd.Series:
    return a / b.where(b != 0)


def log(s: pd.Series) -> pd.Series:
    """Natural log, as a Series."""
    return pd.Series(np.log(s.to_numpy(dtype=float)), index=s.index)


def sqrt(s: pd.Series) -> pd.Series:
    return pd.Series(np.sqrt(s.to_numpy(dtype=float)), index=s.index)


def log_returns(s: pd.Series) -> pd.Series:
    return log(s / s.shift(1))
