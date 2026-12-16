"""Family H: relative / cross-sectional: how a symbol compares to everything else (SPEC §6.2).

Computed on the decision-time panel: every row at a timestamp is compared with the other rows at
that same timestamp only. Ranks are percentiles in [0, 1] (rolling-free, scale-free normalization).
"""

from __future__ import annotations

import pandas as pd

from walkforward.features.base import Family, Kind
from walkforward.features.registry import register

H, INTRA = Family.RELATIVE, Kind.INTRADAY
MARKET = "SPY"


def vs_market(panel: pd.DataFrame, column: str) -> pd.Series:
    """`column` minus SPY's value at the same timestamp."""
    ts = panel.index.get_level_values("timestamp")
    spy = (
        panel[column].xs(MARKET, level="symbol") if MARKET in panel.index.get_level_values("symbol") else None
    )
    if spy is None:
        return pd.Series(float("nan"), index=panel.index)
    out: pd.Series = panel[column] - spy.reindex(ts).to_numpy()
    return out


def xs_rank(panel: pd.DataFrame, column: str) -> pd.Series:
    """Percentile rank of `column` across the symbols at each timestamp."""
    return panel[column].groupby(level="timestamp").rank(pct=True)


@register("ret_15m_vs_spy", H, INTRA, "15min", cross=True, requires=("ret_15m",))
def ret_15m_vs_spy(panel: pd.DataFrame) -> pd.Series:
    """15-minute return minus SPY's."""
    return vs_market(panel, "ret_15m")


@register("ret_60m_vs_spy", H, INTRA, "60min", cross=True, requires=("ret_60m",))
def ret_60m_vs_spy(panel: pd.DataFrame) -> pd.Series:
    """60-minute return minus SPY's."""
    return vs_market(panel, "ret_60m")


@register("ret_session_vs_spy", H, INTRA, "session", cross=True, requires=("ret_session",))
def ret_session_vs_spy(panel: pd.DataFrame) -> pd.Series:
    """Return since the open minus SPY's."""
    return vs_market(panel, "ret_session")


@register("rank_ret_60m", H, INTRA, "60min", cross=True, requires=("ret_60m",))
def rank_ret_60m(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of the 60-minute return."""
    return xs_rank(panel, "ret_60m")


@register("rank_ret_session", H, INTRA, "session", cross=True, requires=("ret_session",))
def rank_ret_session(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of the return since the open."""
    return xs_rank(panel, "ret_session")


@register("rank_ret_5d", H, INTRA, "5d", cross=True, requires=("ret_5d",))
def rank_ret_5d(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of the 5-day return (short-term reversal candidates rank low)."""
    return xs_rank(panel, "ret_5d")


@register("rank_rel_dvol", H, INTRA, "20d", cross=True, requires=("rel_dvol_tod",))
def rank_rel_dvol(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of today's relative dollar volume."""
    return xs_rank(panel, "rel_dvol_tod")


@register("rank_rv_30m", H, INTRA, "30min", cross=True, requires=("rv_30m",))
def rank_rv_30m(panel: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of 30-minute realized volatility."""
    return xs_rank(panel, "rv_30m")
