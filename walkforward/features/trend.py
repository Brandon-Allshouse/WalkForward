"""Family B: trend: direction and strength (SPEC §6.2)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from walkforward.features.base import Family, Kind, SymbolFrame, mask_window, per_session
from walkforward.features.registry import register

B, INTRA = Family.TREND, Kind.INTRADAY


@register("ma_dist_60m", B, INTRA, "60min")
def ma_dist_60m(f: SymbolFrame) -> pd.Series:
    """Price vs its 60-minute moving average (same session)."""
    return f.close / mask_window(f, f.close.rolling(60).mean(), 60) - 1


def _regression(f: SymbolFrame, window: int) -> tuple[pd.Series, pd.Series]:
    """Rolling OLS of price on time: (slope per bar / price, R²), inside the session."""

    def make() -> tuple[pd.Series, pd.Series]:
        t = pd.Series(np.arange(len(f), dtype=float), index=f.index)
        x = f.close
        cov = x.rolling(window).cov(t)
        var_t = t.rolling(window).var()
        corr = x.rolling(window).corr(t)
        slope = mask_window(f, cov / var_t, window) / x
        r2 = mask_window(f, corr**2, window)
        return slope, r2

    key = f"reg_{window}"
    if key not in f._cache:
        slope, r2 = make()
        f._cache[key] = slope
        f._cache[key + "_r2"] = r2
    return f._cache[key], f._cache[key + "_r2"]


@register("slope_60m", B, INTRA, "60min")
def slope_60m(f: SymbolFrame) -> pd.Series:
    """Linear-regression trend over the last 60 minutes, as return per hour."""
    return _regression(f, 60)[0] * 60


@register("trend_r2_60m", B, INTRA, "60min")
def trend_r2_60m(f: SymbolFrame) -> pd.Series:
    """How clean the 60-minute trend is: R² of price on time (0 = noise, 1 = straight line)."""
    return _regression(f, 60)[1]


@register("ma_dist_20d", B, INTRA, "20d")
def ma_dist_20d(f: SymbolFrame) -> pd.Series:
    """Price vs the average of the previous 20 sessions' closes."""
    avg = f.session_close().shift(1).rolling(20).mean()
    return f.close / per_session(f, avg) - 1


@register("breakout_20d", B, INTRA, "20d")
def breakout_20d(f: SymbolFrame) -> pd.Series:
    """Price vs the highest close of the previous 20 sessions (> 0: a 20-day breakout)."""
    high = f.session_close().shift(1).rolling(20).max()
    return f.close / per_session(f, high) - 1
