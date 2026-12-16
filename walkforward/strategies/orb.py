"""Opening range breakout (SPEC §5.2), intraday.

The opening range is the high and low of the first `range_minutes` of each session. Once it is
complete, the first bar that *closes* above the range high is a long signal (below the low: a
short signal, only with `allow_short` and shorting enabled). Entry is a market order at the next
bar; the stop sits at the other side of the range. One entry per symbol per session, no new
entries in the last `last_entry_minutes_before_close`, and everything is closed
`exit_minutes_before_close` before the close (the engine's 5-minute flatten is the backstop).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, OrderType, Side
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyParams,
    bar_length,
    entry_order,
    flatten_orders,
    session_of,
)

NS_PER_MINUTE = 60 * 10**9


class OrbParams(StrategyParams):
    range_minutes: int = Field(default=30, ge=1, le=120)
    weight: float = Field(default=0.10, gt=0, le=1)
    allow_short: bool = False
    use_stop: bool = True
    last_entry_minutes_before_close: int = Field(default=60, ge=0)
    exit_minutes_before_close: int = Field(default=10, ge=6)  # before the engine's 5-minute flatten


def session_bounds(bars: pd.DataFrame, calendar: MarketCalendar) -> tuple[np.ndarray, np.ndarray]:
    """Each bar's session open and close (int64 ns, UTC) from the market calendar."""
    sessions = session_of(bars)
    bounds = {d: calendar.open_close(d) for d in pd.unique(sessions.to_numpy())}
    opens = np.array([bounds[d][0].value for d in sessions], dtype=np.int64)
    closes = np.array([bounds[d][1].value for d in sessions], dtype=np.int64)
    return opens, closes


class OpeningRangeBreakout(ParamStrategy[OrbParams]):
    name = "orb"
    horizon = "intraday"
    params_model = OrbParams

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Columns `orb_high`, `orb_low` (NaN until the range is complete) and `orb_signal`
        (+1/-1 on the session's first breakout bar, else 0). Causal: each value uses only the
        session's bars up to and including its own."""
        p = self.p
        calendar = self.env.calendar or MarketCalendar()
        opens, closes = session_bounds(bars, calendar)
        start = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).as_unit("ns").asi8
        blen = bar_length(bars, self.env.bar).value
        range_end = opens + p.range_minutes * NS_PER_MINUTE
        in_range = start < range_end
        ready = start + blen >= range_end  # the range is complete at this bar's close
        key = [bars.index.get_level_values("symbol"), session_of(bars).to_numpy()]
        high = bars["high"].where(in_range).groupby(key).transform("max")
        low = bars["low"].where(in_range).groupby(key).transform("min")
        high, low = high.where(ready), low.where(ready)
        can_enter = ready & (start + blen <= closes - p.last_entry_minutes_before_close * NS_PER_MINUTE)
        up = can_enter & (bars["close"] > high).to_numpy()
        down = can_enter & (bars["close"] < low).to_numpy() & p.allow_short
        breakout = pd.Series(up | down, index=bars.index)
        first = breakout & (breakout.groupby(key).cumsum() == 1)
        signal = np.where(first & up, 1.0, np.where(first & down, -1.0, 0.0))
        return pd.DataFrame({"orb_high": high, "orb_low": low, "orb_signal": signal}, index=bars.index)

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        if ctx.minutes_to_close() <= p.exit_minutes_before_close:
            return flatten_orders(ctx)
        cs = data.cross_section("close", "orb_signal", "orb_high", "orb_low")
        orders: list[Order] = []
        for i, symbol in enumerate(cs.symbols):
            if ctx.orders_for(symbol):
                continue
            position = ctx.position(symbol)
            signal = cs.values["orb_signal"][i]
            if position == 0 and signal != 0:
                short = signal < 0
                if short and not self.env.shorting_enabled:
                    continue
                side = Side.SELL if short else Side.BUY
                order = entry_order(ctx, symbol, p.weight, cs.values["close"][i], side)
                if order is not None:
                    orders.append(order)
            elif position != 0 and p.use_stop:
                stop = cs.values["orb_low" if position > 0 else "orb_high"][i]
                if np.isfinite(stop) and stop > 0:
                    side = Side.SELL if position > 0 else Side.BUY
                    orders.append(Order(symbol, side, abs(position), OrderType.STOP, stop_price=float(stop)))
        return orders
