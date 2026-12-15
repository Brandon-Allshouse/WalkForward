"""RSI(2) reversion (SPEC §5.4), swing, daily bars.

Buy oversold dips in an uptrend: RSI(`rsi_period`) below `entry_below` while the close is above
its `trend_sma`-day average. Exit on a bounce (RSI above `exit_above`, or the close above its
`exit_sma`-day average) or after `max_hold_sessions` sessions, so the engine's 5-day limit stays
a backstop. Indicators use split/dividend-adjusted closes (scale-invariant, see `ADJ_FACTOR`).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order
from walkforward.strategies.base import (
    Context,
    Decision,
    HoldingTracker,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    adjusted_close,
    entry_order,
    exit_order,
)


class Rsi2Params(StrategyParams):
    rsi_period: int = Field(default=2, ge=2)
    entry_below: float = Field(default=10.0, gt=0, lt=100)
    exit_above: float = Field(default=70.0, gt=0, lt=100)
    trend_sma: int = Field(default=200, ge=2)
    exit_sma: int = Field(default=5, ge=0)  # 0: no moving-average exit
    max_hold_sessions: int = Field(default=4, ge=1, le=4)
    weight: float = Field(default=0.10, gt=0, le=1)


def rsi(close: pd.Series, period: int) -> pd.Series:
    """Wilder's RSI of one series (100 when there were no losses; NaN until `period` changes)."""
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    out = 100 - 100 / (1 + gain / loss)
    return out.where(loss > 0, np.where(gain.notna(), 100.0, np.nan))


class Rsi2Reversion(ParamStrategy[Rsi2Params]):
    name = "rsi2"
    horizon = "swing"
    params_model = Rsi2Params

    def __init__(self, params: Rsi2Params, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.holding = HoldingTracker()

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Columns `rsi`, `rsi_trend` (1 if above the trend average) and `rsi_bounce` (1 if above
        the exit average). Per symbol, from past and current closes only."""
        p = self.p
        adj = adjusted_close(bars)
        by = adj.groupby(bars.index.get_level_values("symbol"), group_keys=False)
        r = by.transform(lambda x: rsi(x, p.rsi_period))
        trend = adj > by.transform(lambda x: x.rolling(p.trend_sma).mean())
        if p.exit_sma:
            bounce = adj > by.transform(lambda x: x.rolling(p.exit_sma).mean())
        else:
            bounce = pd.Series(False, index=bars.index)
        return pd.DataFrame(
            {"rsi": r, "rsi_trend": trend.astype(float), "rsi_bounce": bounce.astype(float)}, index=bars.index
        )

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        self.holding.update(ctx)
        cs = data.cross_section("close", "rsi", "rsi_trend", "rsi_bounce")
        orders: list[Order] = []
        for i, symbol in enumerate(cs.symbols):
            value = cs.values["rsi"][i]
            if not np.isfinite(value) or ctx.orders_for(symbol):
                continue
            order: Order | None = None
            if ctx.position(symbol) > 0:
                held = self.holding.sessions_held(ctx, symbol)
                if value > p.exit_above or cs.values["rsi_bounce"][i] > 0 or held + 1 >= p.max_hold_sessions:
                    order = exit_order(ctx, symbol)
            elif ctx.position(symbol) == 0 and value < p.entry_below and cs.values["rsi_trend"][i] > 0:
                order = entry_order(ctx, symbol, p.weight, cs.values["close"][i])
            if order is not None:
                orders.append(order)
        return orders
