"""Intraday momentum on index ETFs (journal 2026-12-21-intraday-momentum; Gao, Han, Li and Zhou 2018).

The first half hour's return (previous session's close to the open + `signal_minutes`) predicts the last
half hour's. On the bar whose next bar starts `entry_minutes_before_close` before the close, buy each
symbol whose first-half-hour return is above `threshold` (with `allow_short` and shorting enabled, sell
short those below `-threshold`). The strategy sends no exits: as an intraday strategy it is flattened by
the engine before the close (`portfolio.intraday_flatten_minutes_before_close`; at 1 minute the exit fills
at the open of the session's last minute bar). One entry per symbol per session.

The signal uses adjusted closes (`adjusted_close`), so an ex-dividend open does not read as a down move.
"Previous close" is the close of the previous session's last bar.
"""

from __future__ import annotations

from datetime import date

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
    StrategyEnv,
    StrategyParams,
    adjusted_close,
    bar_length,
    entry_order,
    session_of,
)

NS_PER_MINUTE = 60 * 10**9
SIGNAL = "im_first_return"


class IntradayMomentumParams(StrategyParams):
    signal_minutes: int = Field(default=30, ge=1, le=120)
    entry_minutes_before_close: int = Field(default=30, ge=2, le=120)
    weight: float = Field(default=0.10, gt=0, le=1)
    threshold: float = Field(default=0.0, ge=0)
    allow_short: bool = False


def first_period_return(bars: pd.DataFrame, calendar: MarketCalendar, minutes: int) -> pd.Series:
    """Per bar: adjusted return from the previous session's last close to the close of the last bar
    ending by the open + `minutes`; NaN on bars ending before that point and on a symbol's first session.
    Causal: a bar's value uses only bars ending at or before its own end."""
    blen = bar_length(bars).value
    start = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).as_unit("ns").asi8
    sessions = session_of(bars).to_numpy()
    opens = {d: calendar.open_close(d)[0].value for d in pd.unique(sessions)}
    cut = np.array([opens[d] for d in sessions], dtype=np.int64) + minutes * NS_PER_MINUTE
    end = start + blen
    close = adjusted_close(bars)
    symbols = bars.index.get_level_values("symbol")
    key = [symbols.to_numpy(), sessions]
    signal_price = close.where(end <= cut).groupby(key).transform("last")
    last = close.groupby(key).last()  # each (symbol, session)'s last close
    prev_last = last.groupby(level=0).shift(1)
    rows = pd.MultiIndex.from_arrays([symbols, pd.Index(sessions)])
    prev = pd.Series(prev_last.reindex(rows).to_numpy(), index=bars.index)
    out = (signal_price / prev - 1).where(end >= cut)
    out.name = SIGNAL
    return out


class IntradayMomentum(ParamStrategy[IntradayMomentumParams]):
    name = "intraday_momentum"
    horizon = "intraday"
    params_model = IntradayMomentumParams

    def __init__(self, params: IntradayMomentumParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        self.bar = pd.Timedelta(minutes=1)
        self.entered: dict[str, date] = {}

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        self.bar = bar_length(bars, self.env.bar)
        if self.bar >= pd.Timedelta(days=1):
            raise ValueError("intraday_momentum needs intraday bars")
        calendar = self.env.calendar or MarketCalendar()
        return first_period_return(bars, calendar, self.p.signal_minutes).to_frame()

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        entry_at = ctx.minutes_to_close() - self.bar.total_seconds() / 60  # next bar's start, before close
        if entry_at != self.p.entry_minutes_before_close:
            return None
        cs = data.cross_section("close", SIGNAL)
        orders: list[Order] = []
        for i, symbol in enumerate(cs.symbols):
            signal = cs.values[SIGNAL][i]
            done = ctx.position(symbol) != 0 or self.entered.get(symbol) == ctx.session
            if done or not np.isfinite(signal):
                continue
            side: Side | None = None
            if signal > self.p.threshold:
                side = Side.BUY
            elif signal < -self.p.threshold and self.p.allow_short and self.env.shorting_enabled:
                side = Side.SELL
            if side is None:
                continue
            order = entry_order(ctx, symbol, self.p.weight, cs.values["close"][i], side)
            if order is not None:
                orders.append(order)
                self.entered[symbol] = ctx.session
        return orders
