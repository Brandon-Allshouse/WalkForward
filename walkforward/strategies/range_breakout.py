"""First close above a one-year trading range (journal 2026-12-22-range-breakout).

Huddart, Lang and Yetman ("Volume and Price Patterns Around a Stock's 52-Week Highs and Lows", Management
Science 2009): when a stock leaves its past trading range, volume jumps, more so the longer the range had
held, and the returns that follow are positive. Long side only. When more names break out than a session has
slots, the most unusual volume that day comes first (Gervais, Kaniel and Mingelgrin, "The High-Volume
Return Premium", Journal of Finance 2001).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.strategies.close_book import CloseBook, CloseBookParams


class RangeBreakoutParams(CloseBookParams):
    range_sessions: int = Field(default=252, ge=3)  # the year ending today
    quiet_sessions: int = Field(default=20, ge=1)  # closes before today that must lie inside the older range
    volume_base_sessions: int = Field(default=49, ge=1)  # sessions before today


class RangeBreakout(CloseBook[RangeBreakoutParams]):
    name = "range_breakout"
    params_model = RangeBreakoutParams
    signal_columns = ("rb_event", "rb_volume")

    def signals(self, close: pd.Series, volume: pd.Series, keys: list[np.ndarray]) -> pd.DataFrame:
        """`rb_event`: 1 on a first close above the range, else 0 (NaN before a full range); `rb_volume`: the
        day's volume over the mean of the sessions before it."""
        p = self.p
        older = p.range_sessions - p.quiet_sessions - 1
        if older < 1:
            raise ValueError("range_sessions must exceed quiet_sessions + 1")
        by = close.groupby(keys)
        top = by.transform(lambda x: x.shift(p.quiet_sessions + 1).rolling(older).max())
        recent = by.transform(lambda x: x.shift(1).rolling(p.quiet_sessions).max())
        event = ((close > top) & (recent <= top)).astype(float).where(top.notna())
        base = volume.groupby(keys).transform(lambda x: x.shift(1).rolling(p.volume_base_sessions).mean())
        return pd.DataFrame({"rb_event": event, "rb_volume": volume / base})

    def pick(self, symbols: np.ndarray, values: dict[str, np.ndarray], free: np.ndarray) -> list[str]:
        hit = np.flatnonzero((values["rb_event"] == 1) & free)
        ranked = sorted((-values["rb_volume"][i], str(symbols[i])) for i in hit)
        return [s for _, s in ranked[: self.p.n_per_session]]
