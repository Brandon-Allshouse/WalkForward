"""Family F: volume and flow: participation and conviction (SPEC §6.2).

Volume is the feed's own (IEX for intraday): a small share of the market, so only ratios of the
feed's volume to its own history are used, never raw volume levels across feeds (§3.5).
Dollar volume (raw price x raw volume) is split-invariant.
"""

from __future__ import annotations

import pandas as pd

from walkforward.features.base import (
    Family,
    Kind,
    SymbolFrame,
    log,
    mask_window,
    per_session,
    safe_div,
    session_cum,
)
from walkforward.features.registry import register

F, INTRA = Family.VOLUME_FLOW, Kind.INTRADAY


@register("rel_dvol_tod", F, INTRA, "20d", cost="medium")
def rel_dvol_tod(f: SymbolFrame) -> pd.Series:
    """Dollar volume so far today vs the average at the same minute over the previous 20 sessions."""
    cum = session_cum(f, f.dollar_volume, "sum")
    minute = f.col("minute").to_numpy()
    usual = cum.groupby(minute).transform(lambda x: x.shift(1).rolling(20, min_periods=5).mean())
    return safe_div(cum, usual)


@register("dvol_15m_share", F, INTRA, "15min")
def dvol_15m_share(f: SymbolFrame) -> pd.Series:
    """Share of today's dollar volume traded in the last 15 minutes."""
    last = mask_window(f, f.dollar_volume.rolling(15).sum(), 15)
    return safe_div(last, session_cum(f, f.dollar_volume, "sum"))


@register("trade_size_rel", F, INTRA, "20d")
def trade_size_rel(f: SymbolFrame) -> pd.Series:
    """Average trade size over the last 30 minutes vs the previous 20 sessions' average."""
    vol, n = f.col("volume"), f.col("trade_count")
    recent = safe_div(mask_window(f, vol.rolling(30).sum(), 30), mask_window(f, n.rolling(30).sum(), 30))
    sess = f.session.to_numpy()
    daily = safe_div(vol.groupby(sess).sum(), n.groupby(sess).sum())
    usual = per_session(f, daily.shift(1).rolling(20, min_periods=5).mean())
    return safe_div(recent, usual)


@register("stale_minutes", F, INTRA, "session")
def stale_minutes(f: SymbolFrame) -> pd.Series:
    """Minutes since the last trade on the feed (an illiquidity signal for thinly traded names)."""
    return f.col("stale_minutes").astype(float)


@register("log_dvol_20d", F, INTRA, "20d")
def log_dvol_20d(f: SymbolFrame) -> pd.Series:
    """Log of the average daily dollar volume over the previous 20 sessions (liquidity)."""
    daily = f.dollar_volume.groupby(f.session.to_numpy()).sum()
    avg = daily.shift(1).rolling(20, min_periods=5).mean()
    return per_session(f, log(avg.where(avg > 0)))
