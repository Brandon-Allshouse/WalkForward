"""VWAP mean reversion (SPEC §5.3), intraday.

Fade large deviations from the session VWAP. The deviation `close / session_vwap - 1` is
z-scored by its rolling standard deviation over the last `lookback_bars` bars. Below
`-entry_z`: buy (above `+entry_z`: short, only with `allow_short` and shorting enabled);
exit when the z-score is back past `-exit_z` (`+exit_z` for shorts). No entries during the first
`warmup_minutes` or the last `last_entry_minutes_before_close`; flat `exit_minutes_before_close`
before the close.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, Side
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyParams,
    bar_length,
    entry_order,
    exit_order,
    flatten_orders,
    session_of,
)
from walkforward.strategies.orb import NS_PER_MINUTE, session_bounds


class VwapParams(StrategyParams):
    lookback_bars: int = Field(default=60, ge=5)
    entry_z: float = Field(default=2.0, gt=0)
    exit_z: float = Field(default=0.0)
    weight: float = Field(default=0.10, gt=0, le=1)
    allow_short: bool = False
    warmup_minutes: int = Field(default=30, ge=0)
    last_entry_minutes_before_close: int = Field(default=30, ge=0)
    exit_minutes_before_close: int = Field(default=10, ge=6)


def session_vwap(bars: pd.DataFrame) -> pd.Series:
    """Volume-weighted average price since the session open, per symbol (causal)."""
    price = bars["vwap"].fillna(bars["close"])
    key = [bars.index.get_level_values("symbol"), session_of(bars).to_numpy()]
    pv = (price * bars["volume"]).groupby(key).cumsum()
    vol = bars["volume"].groupby(key).cumsum()
    out = (pv / vol.where(vol > 0)).groupby(key).ffill()
    return out.fillna(bars["close"])


class VwapReversion(ParamStrategy[VwapParams]):
    name = "vwap_reversion"
    horizon = "intraday"
    params_model = VwapParams

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Columns `vw_z` (z-scored deviation from session VWAP) and `vw_entry` (1 inside the
        entry window). Rolling statistics use past bars only."""
        p = self.p
        dev = bars["close"] / session_vwap(bars) - 1
        symbol = bars.index.get_level_values("symbol")
        std = dev.groupby(symbol).transform(lambda x: x.rolling(p.lookback_bars).std())
        z = dev / std.where(std > 0)
        opens, closes = session_bounds(bars, self.env.calendar or MarketCalendar())
        start = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).as_unit("ns").asi8
        blen = bar_length(bars, self.env.bar).value
        window = (start + blen >= opens + p.warmup_minutes * NS_PER_MINUTE) & (
            start + blen <= closes - p.last_entry_minutes_before_close * NS_PER_MINUTE
        )
        return pd.DataFrame({"vw_z": z, "vw_entry": window.astype(float)}, index=bars.index)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        if ctx.minutes_to_close() <= p.exit_minutes_before_close:
            return flatten_orders(ctx)
        cs = data.cross_section("close", "vw_z", "vw_entry")
        orders: list[Order] = []
        for i, symbol in enumerate(cs.symbols):
            z = cs.values["vw_z"][i]
            if not np.isfinite(z) or ctx.orders_for(symbol):
                continue
            position = ctx.position(symbol)
            order: Order | None = None
            if (position > 0 and z > -p.exit_z) or (position < 0 and z < p.exit_z):
                order = exit_order(ctx, symbol)
            elif position == 0 and cs.values["vw_entry"][i] > 0:
                if z < -p.entry_z:
                    order = entry_order(ctx, symbol, p.weight, cs.values["close"][i])
                elif z > p.entry_z and p.allow_short and self.env.shorting_enabled:
                    order = entry_order(ctx, symbol, p.weight, cs.values["close"][i], Side.SELL)
            if order is not None:
                orders.append(order)
        return orders
