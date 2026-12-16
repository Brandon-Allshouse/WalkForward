"""Family D: mean reversion: stretch away from "fair" levels (SPEC §6.2)."""

from __future__ import annotations

import pandas as pd

from walkforward.features.base import (
    Family,
    Kind,
    SymbolFrame,
    mask_window,
    per_session,
    safe_div,
    session_cum,
)
from walkforward.features.registry import register

D, INTRA = Family.MEAN_REVERSION, Kind.INTRADAY


@register("vwap_dist", D, INTRA, "session")
def vwap_dist(f: SymbolFrame) -> pd.Series:
    """Price vs the session's volume-weighted average price so far."""
    vol = f.col("volume")
    pv = session_cum(f, f.adj("vwap").fillna(f.close) * vol, "sum")
    vwap = safe_div(pv, session_cum(f, vol, "sum"))
    return f.close / vwap - 1


@register("bb_pct_60m", D, INTRA, "60min")
def bb_pct_60m(f: SymbolFrame) -> pd.Series:
    """Bollinger %b over 60 minutes: 0 at the lower band (mean - 2 sd), 1 at the upper."""
    mean = f.close.rolling(60).mean()
    sd = f.close.rolling(60).std()
    return mask_window(f, safe_div(f.close - (mean - 2 * sd), 4 * sd), 60)


@register("z_20d", D, INTRA, "20d")
def z_20d(f: SymbolFrame) -> pd.Series:
    """Z-score of the price vs the previous 20 sessions' closes."""
    closes = f.session_close().shift(1)
    mean = per_session(f, closes.rolling(20).mean())
    sd = per_session(f, closes.rolling(20).std())
    return safe_div(f.close - mean, sd)
