"""Overnight drift (SPEC §5.5): buy near the close, sell at the next open.

On intraday bars: buy on the bar `entry_minutes_before_close` before the close (it fills at the
next bar's open), then send the sell on the session's last bar; an order sent on the last bar is
for the next session, so it fills at the next session's first bar open. Equal weight per symbol,
capped at the per-position limit.

`decompose_returns` splits a symbol's adjusted daily return into its overnight (previous close
to open) and intraday (open to close) parts: the analysis that motivates the strategy.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    bar_length,
    entry_order,
    exit_order,
)


class OvernightParams(StrategyParams):
    entry_minutes_before_close: int = Field(default=2, ge=2)
    weight: float | None = Field(default=None, gt=0, le=1)  # None: equal weight, capped per position


class OvernightDrift(ParamStrategy[OvernightParams]):
    name = "overnight"
    horizon = "overnight"
    params_model = OvernightParams

    def __init__(self, params: OvernightParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.bar_minutes = 1.0
        self.entered: dict[str, date] = {}

    def prepare(self, bars: pd.DataFrame) -> None:
        length = bar_length(bars, self.env.bar)
        if length >= pd.Timedelta(days=1):
            raise ValueError("overnight drift needs intraday bars (buy near the close, sell at the open)")
        self.bar_minutes = length.total_seconds() / 60

    def weight(self, data: DataView) -> float:
        if self.p.weight is not None:
            return self.p.weight
        n = len(self.env.symbols or data.symbols)
        return min(self.env.max_position_fraction, 1 / max(n, 1))

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        minutes_left = ctx.minutes_to_close()
        last_bar = minutes_left <= self.bar_minutes
        cs = data.cross_section("close")
        orders: list[Order] = []
        for i, symbol in enumerate(cs.symbols):
            if ctx.orders_for(symbol):
                continue
            order: Order | None = None
            if ctx.position(symbol) > 0:
                if last_bar or self.entered.get(symbol) != ctx.session:
                    order = exit_order(ctx, symbol)
            elif (
                self.bar_minutes < minutes_left <= self.p.entry_minutes_before_close
                and self.entered.get(symbol) != ctx.session
            ):
                order = entry_order(ctx, symbol, self.weight(data), cs.values["close"][i])
                self.entered[symbol] = ctx.session
            if order is not None:
                orders.append(order)
        return orders


def decompose_returns(daily: pd.DataFrame) -> pd.DataFrame:
    """Cumulative growth of $1 from overnight moves only, intraday moves only, and both (one symbol).

    `daily`: adjusted daily bars of one symbol (`open`, `close`), indexed by timestamp or
    `[timestamp, symbol]`. Overnight = open / previous close - 1; intraday = close / open - 1.
    """
    if isinstance(daily.index, pd.MultiIndex):
        daily = daily.droplevel("symbol")
    df = daily.sort_index()
    overnight = (df["open"] / df["close"].shift(1) - 1).fillna(0.0)
    intraday = df["close"] / df["open"] - 1
    total = (1 + overnight) * (1 + intraday) - 1
    return pd.DataFrame(
        {
            "overnight": np.cumprod(1 + overnight.to_numpy()),
            "intraday": np.cumprod(1 + intraday.to_numpy()),
            "total": np.cumprod(1 + total.to_numpy()),
        },
        index=df.index,
    )
