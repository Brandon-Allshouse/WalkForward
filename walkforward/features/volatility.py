"""Family E: volatility: how much and how violently it moves (SPEC §6.2).

Intraday volatilities are scaled to a full session (x sqrt(390)) so they compare with daily ones.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from walkforward.features.base import (
    Family,
    Kind,
    SymbolFrame,
    log,
    log_returns,
    mask_window,
    per_session,
    safe_div,
    sqrt,
)
from walkforward.features.registry import register

E, INTRA = Family.VOLATILITY, Kind.INTRADAY
SESSION_MINUTES = 390


def _minute_logret(f: SymbolFrame) -> pd.Series:
    """1-minute log returns inside the session (the first minute's overnight move excluded)."""
    return f.cached("logret_1m", lambda: mask_window(f, log_returns(f.close), 2))


@register("rv_30m", E, INTRA, "30min")
def rv_30m(f: SymbolFrame) -> pd.Series:
    """Realized volatility of the last 30 one-minute returns, per session."""
    return f.cached(
        "rv_30m", lambda: mask_window(f, _minute_logret(f).rolling(30).std(), 31) * np.sqrt(SESSION_MINUTES)
    )


@register("rv_session", E, INTRA, "session")
def rv_session(f: SymbolFrame) -> pd.Series:
    """Realized volatility of today's one-minute returns so far, per session."""
    r = _minute_logret(f)
    sess = f.session.to_numpy()
    n = r.notna().astype(float).groupby(sess).cumsum()
    s1 = r.fillna(0).groupby(sess).cumsum()
    s2 = (r.fillna(0) ** 2).groupby(sess).cumsum()
    var = (s2 - s1**2 / n) / (n - 1)
    return sqrt(var.where(n >= 5).clip(lower=0)) * float(np.sqrt(SESSION_MINUTES))


def _rv_20d(f: SymbolFrame) -> pd.Series:
    def make() -> pd.Series:
        daily = log(f.session_close() / f.session_close().shift(1))
        return per_session(f, daily.shift(1).rolling(20).std())

    return f.cached("rv_20d", make)


@register("rv_20d", E, INTRA, "20d")
def rv_20d(f: SymbolFrame) -> pd.Series:
    """Daily close-to-close volatility over the previous 20 sessions."""
    return _rv_20d(f)


@register("vol_ratio", E, INTRA, "20d")
def vol_ratio(f: SymbolFrame) -> pd.Series:
    """Recent 30-minute volatility relative to the 20-day daily volatility (> 1: unusually active)."""
    return safe_div(rv_30m(f), _rv_20d(f))


@register("parkinson_20d", E, INTRA, "20d")
def parkinson_20d(f: SymbolFrame) -> pd.Series:
    """Parkinson (high-low range) volatility estimator over the previous 20 sessions."""
    sess = f.session.to_numpy()
    high = f.adj("high").groupby(sess).max()
    low = f.adj("low").groupby(sess).min()
    hl = log(high / low) ** 2
    est = sqrt(hl.shift(1).rolling(20).mean() / (4 * np.log(2)))
    return per_session(f, est)
