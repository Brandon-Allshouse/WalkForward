"""Family I: market regime and breadth: what kind of market it is right now (SPEC §6.2).

Market-wide values at each decision time, the same for every symbol at that timestamp.
"""

from __future__ import annotations

import pandas as pd

from walkforward.features.base import Family, Kind
from walkforward.features.registry import register
from walkforward.features.relative import MARKET

R, INTRA = Family.REGIME, Kind.INTRADAY


def _broadcast(panel: pd.DataFrame, per_ts: pd.Series) -> pd.Series:
    return pd.Series(per_ts.reindex(panel.index.get_level_values("timestamp")).to_numpy(), index=panel.index)


def _market(panel: pd.DataFrame, column: str) -> pd.Series:
    if MARKET not in panel.index.get_level_values("symbol"):
        return pd.Series(float("nan"), index=panel.index)
    return _broadcast(panel, panel[column].xs(MARKET, level="symbol"))


@register("mkt_ret_session", R, INTRA, "session", cross=True, requires=("ret_session",))
def mkt_ret_session(panel: pd.DataFrame) -> pd.Series:
    """SPY's return since the open."""
    return _market(panel, "ret_session")


@register("mkt_rv_30m", R, INTRA, "30min", cross=True, requires=("rv_30m",))
def mkt_rv_30m(panel: pd.DataFrame) -> pd.Series:
    """SPY's 30-minute realized volatility."""
    return _market(panel, "rv_30m")


@register("breadth_session", R, INTRA, "session", cross=True, requires=("ret_session",))
def breadth_session(panel: pd.DataFrame) -> pd.Series:
    """Share of symbols up since the open."""
    up = (panel["ret_session"] > 0).where(panel["ret_session"].notna())
    return _broadcast(panel, up.groupby(level="timestamp").mean())


@register("breadth_ma_20d", R, INTRA, "20d", cross=True, requires=("ma_dist_20d",))
def breadth_ma_20d(panel: pd.DataFrame) -> pd.Series:
    """Share of symbols above their 20-day average close."""
    above = (panel["ma_dist_20d"] > 0).where(panel["ma_dist_20d"].notna())
    return _broadcast(panel, above.groupby(level="timestamp").mean())


@register("dispersion_60m", R, INTRA, "60min", cross=True, requires=("ret_60m",))
def dispersion_60m(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional standard deviation of 60-minute returns (high: stock-picking market)."""
    return _broadcast(panel, panel["ret_60m"].groupby(level="timestamp").std())
