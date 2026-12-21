"""Family J: cross-asset and macro (SPEC §6.2).

A market-wide value is the same for every stock at a timestamp, so a linear cross-sectional ranker
can't use it; these features are per-stock: the stock's return relative to its own sector ETF.

Sector membership comes from `configs/events/relative_gaps.yaml` (shared with the relative-gap scan).
It is static (today's sectors over the whole history), so it is NOT point-in-time: see the YAML's
notes on known reclassifications. Stocks without a mapped sector (and XLC / XLRE names, whose ETFs
aren't cached) are measured against SPY, so for them the value equals the family-H `_vs_spy` one.
Every row is compared with its sector ETF's row at the same timestamp only (no other time).
"""

from __future__ import annotations

from functools import cache

import numpy as np
import pandas as pd

from walkforward.events.relative import load_relative_config
from walkforward.features.base import Family, Kind
from walkforward.features.registry import register

J, INTRA = Family.CROSS_ASSET, Kind.INTRADAY


@cache
def sector_map() -> tuple[str, dict[str, str]]:
    """(market ETF, symbol -> its sector ETF)."""
    cfg = load_relative_config()
    return cfg.market, {s: etf for etf, symbols in cfg.sectors.items() for s in symbols}


def vs_sector(panel: pd.DataFrame, column: str, mapping: dict[str, str], market: str) -> pd.Series:
    """`column` minus the value of the symbol's sector ETF (else `market`) at the same timestamp."""
    ts = panel.index.get_level_values("timestamp")
    symbols = panel.index.get_level_values("symbol")
    reference = pd.Index([mapping.get(s, market) for s in symbols])
    values = panel[column]
    lookup = pd.MultiIndex.from_arrays([ts, reference], names=["timestamp", "symbol"])
    ref = values.reindex(lookup).to_numpy(dtype=float)
    out = pd.Series(values.to_numpy(dtype=float) - ref, index=panel.index)
    return out.where(np.isfinite(out))


@register("ret_15m_vs_sector", J, INTRA, "15min", cross=True, requires=("ret_15m",))
def ret_15m_vs_sector(panel: pd.DataFrame) -> pd.Series:
    """15-minute return minus the stock's sector ETF's (static map; SPY if unmapped)."""
    market, mapping = sector_map()
    return vs_sector(panel, "ret_15m", mapping, market)


@register("ret_60m_vs_sector", J, INTRA, "60min", cross=True, requires=("ret_60m",))
def ret_60m_vs_sector(panel: pd.DataFrame) -> pd.Series:
    """60-minute return minus the stock's sector ETF's (static map; SPY if unmapped)."""
    market, mapping = sector_map()
    return vs_sector(panel, "ret_60m", mapping, market)


@register("ret_session_vs_sector", J, INTRA, "session", cross=True, requires=("ret_session",))
def ret_session_vs_sector(panel: pd.DataFrame) -> pd.Series:
    """Return since the open minus the stock's sector ETF's (static map; SPY if unmapped)."""
    market, mapping = sector_map()
    return vs_sector(panel, "ret_session", mapping, market)
