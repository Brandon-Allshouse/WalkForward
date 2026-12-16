"""Family C: momentum: speed of moves and its change (SPEC §6.2)."""

from __future__ import annotations

import pandas as pd

from walkforward.features.base import Family, Kind, SymbolFrame, in_session_shift, mask_window, safe_div
from walkforward.features.price_action import ret_15m
from walkforward.features.registry import register

C, INTRA = Family.MOMENTUM, Kind.INTRADAY


@register("rsi_30m", C, INTRA, "30min")
def rsi_30m(f: SymbolFrame) -> pd.Series:
    """RSI of 1-minute moves over the last 30 minutes (simple averages; 0-100, 50 = balanced)."""
    diff = f.close.diff()
    gain = diff.clip(lower=0).rolling(30).mean()
    loss = (-diff).clip(lower=0).rolling(30).mean()
    rsi = 100 - 100 / (1 + safe_div(gain, loss))
    rsi = rsi.where(~((loss == 0) & (gain > 0)), 100.0)
    return mask_window(f, rsi, 31)


@register("mom_accel_15m", C, INTRA, "30min")
def mom_accel_15m(f: SymbolFrame) -> pd.Series:
    """Change in 15-minute momentum: this 15-minute return minus the previous one."""
    r = ret_15m(f)
    return r - in_session_shift(f, r, 15)


@register("macd_hist", C, INTRA, "~60min")
def macd_hist(f: SymbolFrame) -> pd.Series:
    """MACD histogram on 1-minute closes (EMA 12/26, signal 9), as a fraction of price."""
    fast = f.close.ewm(span=12, adjust=False).mean()
    slow = f.close.ewm(span=26, adjust=False).mean()
    macd = fast - slow
    hist = macd - macd.ewm(span=9, adjust=False).mean()
    return hist / f.close
