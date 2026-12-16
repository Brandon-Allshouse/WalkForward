"""`wf market`: a snapshot of the current market regime (SPEC §6.2) from cached SIP daily bars.

Trend (SPY vs its 20/50/200-day averages), volatility (20-day realized vs its one-year median),
breadth (share of the stock universe above its 50-day average, advancers on the day), dispersion
(cross-sectional spread of the day's returns), correlation (average pairwise 60-day correlation of
the 50 largest universe members) and the sector ETFs' 20-day returns. Rates, credit and news join
with families J and L. Everything is as of a session's close, from data available at that time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from walkforward.data.bars import Feed, Timeframe
from walkforward.data.service import DataContext, universe_path
from walkforward.data.universe import members_on

SECTORS = ("XLE", "XLF", "XLK", "XLV", "XLY", "XLP", "XLI", "XLU", "XLB")
HISTORY_SESSIONS = 260


@dataclass
class MarketState:
    session: date
    spy_close: float
    spy_vs_ma: dict[int, float]  # window -> close / MA - 1
    spy_ret_20d: float
    spy_drawdown: float  # from the one-year high
    vol_20d: float  # annualized
    vol_median_1y: float
    breadth_50d: float
    advancers: float
    dispersion: float
    correlation_60d: float
    sectors_20d: dict[str, float] = field(default_factory=dict)

    @property
    def trend(self) -> str:
        above = [w for w, v in self.spy_vs_ma.items() if math.isfinite(v) and v > 0]
        if len(above) == len(self.spy_vs_ma):
            return "uptrend"
        if not above:
            return "downtrend"
        return "mixed"

    @property
    def volatility(self) -> str:
        if not (math.isfinite(self.vol_20d) and math.isfinite(self.vol_median_1y)):
            return "unknown"
        ratio = self.vol_20d / self.vol_median_1y
        return "high" if ratio > 1.25 else "low" if ratio < 0.8 else "normal"

    def lines(self) -> list[str]:
        ma = ", ".join(f"{w}d {v:+.1%}" for w, v in self.spy_vs_ma.items())
        sectors = ", ".join(f"{s} {r:+.1%}" for s, r in sorted(self.sectors_20d.items(), key=lambda x: -x[1]))
        return [
            f"Market state as of {self.session}",
            f"trend: {self.trend} (SPY {self.spy_close:.2f}; vs MA {ma}; 20d {self.spy_ret_20d:+.1%}; "
            f"{self.spy_drawdown:.1%} from the 1-year high)",
            f"volatility: {self.volatility} (20d {self.vol_20d:.1%} annualized "
            f"vs 1-year median {self.vol_median_1y:.1%})",
            f"breadth: {self.breadth_50d:.0%} of the universe above its 50-day average; "
            f"{self.advancers:.0%} up today",
            f"dispersion: {self.dispersion:.2%} cross-sectional sd of today's returns; "
            f"avg 60d correlation {self.correlation_60d:.2f}",
            f"sectors (20d): {sectors}",
        ]


def _closes(ctx: DataContext, symbols: list[str], start: date, end: date) -> pd.DataFrame:
    bars = ctx.cache.get_bars(
        symbols, start, end, Timeframe.DAY1, feed=Feed.SIP, offline=True, adjusted=True, actions=ctx.actions
    )
    if bars.empty:
        return pd.DataFrame()
    closes = bars["close"].unstack("symbol")
    closes.index = pd.DatetimeIndex(closes.index).tz_convert("America/New_York").date
    return closes


def market_state(ctx: DataContext, session: date, core: list[str]) -> MarketState:
    start = ctx.calendar.offset_sessions(session, -HISTORY_SESSIONS)
    path = universe_path(ctx)
    members = members_on(pd.read_parquet(path), session) if path.exists() else []
    closes = _closes(ctx, list(dict.fromkeys(["SPY", *core, *members])), start, session)
    if "SPY" not in closes or closes["SPY"].dropna().empty:
        raise ValueError(f"no SPY daily bars cached up to {session}: run `wf fetch`")
    spy = closes["SPY"].dropna()
    rets = closes.pct_change(fill_method=None)
    spy_rets = rets["SPY"].dropna()
    vol = spy_rets.rolling(20).std() * math.sqrt(252)
    last = closes.index[-1]
    stocks = [m for m in members if m in closes]
    today = rets.loc[last, stocks].dropna() if stocks else pd.Series(dtype=float)
    above = (
        (closes[stocks].iloc[-1] > closes[stocks].rolling(50).mean().iloc[-1])
        if stocks
        else pd.Series(dtype=bool)
    )
    top = stocks[:50]
    corr = rets[top].tail(60).corr().to_numpy() if len(top) > 1 else np.full((1, 1), np.nan)
    off = corr[~np.eye(len(corr), dtype=bool)] if len(corr) > 1 else np.array([np.nan])
    return MarketState(
        session=last,
        spy_close=float(spy.iloc[-1]),
        spy_vs_ma={
            w: float(spy.iloc[-1] / spy.tail(w).mean() - 1) if len(spy) >= w else float("nan")
            for w in (20, 50, 200)
        },
        spy_ret_20d=float(spy.iloc[-1] / spy.iloc[-21] - 1) if len(spy) > 20 else float("nan"),
        spy_drawdown=float(spy.iloc[-1] / spy.max() - 1),
        vol_20d=float(vol.iloc[-1]),
        vol_median_1y=float(vol.dropna().median()),
        breadth_50d=float(above.mean()) if len(above) else float("nan"),
        advancers=float((today > 0).mean()) if len(today) else float("nan"),
        dispersion=float(today.std()) if len(today) > 1 else float("nan"),
        correlation_60d=float(np.nanmean(off)) if np.isfinite(off).any() else float("nan"),
        sectors_20d={
            s: float(closes[s].iloc[-1] / closes[s].iloc[-21] - 1)
            for s in SECTORS
            if s in closes and len(closes[s].dropna()) > 20
        },
    )
