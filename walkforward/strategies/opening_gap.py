"""Opening gap (event-driven intraday, long only): trade the morning after a large overnight gap.

The event is the opening scan's row (`walkforward/events/opening.py`): `minutes` after the open the gap
against the previous official close (`gap_k`, share-basis adjusted) and the opening volume against its
recent base (`rvol`) are known. Two long-only variants (a cash account can't short):

- `direction: up`, **gap-and-go**: the stock gapped up by at least `min_gap` on heavy volume; buy the
  first bar after the window that closes above the opening range high (the move continues).
- `direction: down`, **gap reversal**: the stock gapped down by at least `min_gap` on heavy volume; buy
  the first bar after the window that closes back above the opening range high (sellers exhausted);
  optionally take profit when the gap fills (`target: prev_close`).

Risk: a stop at the opening range low (`stop: range_low`); no new entries in the last
`last_entry_minutes_before_close`; flat `exit_minutes_before_close` before the close (the engine's
5-minute flatten is the backstop). At most `max_positions` at a time and, as a **cash account** must
(only settled cash buys; a day trade's sale settles the next day), buys per session of at most
`daily_budget` x the session's starting equity.

Inputs: the session's own minute bars plus two pre-open context columns the runner adds from the
opening scan (`prev_close`, `rvol_base`); the live runner computes them with the same function.

`gap_basis` (default `raw`): with `market`, `sector` or `sector_beta` the rule selects on the gap *net of
a reference gap* (SPY's, the sector ETF's, or beta x the sector ETF's over the same window;
`walkforward/events/relative.py`): the runner adds that reference as `ref_gap` on the bars that start at
or after the window's end (when it is known), and the strategy subtracts it from its own gap.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd
from pydantic import Field

from walkforward.config import GapBasis
from walkforward.data.calendar import MarketCalendar
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order, OrderType, Side
from walkforward.events.opening import CONTEXT
from walkforward.events.relative import REFERENCE
from walkforward.strategies.base import (
    Context,
    Decision,
    ParamStrategy,
    StrategyEnv,
    StrategyParams,
    bar_length,
    entry_order,
    exit_order,
    flatten_orders,
    session_of,
)
from walkforward.strategies.orb import NS_PER_MINUTE, session_bounds


class OpeningGapParams(StrategyParams):
    minutes: int = Field(default=15, ge=1, le=120)  # the opening window (the scan's `events.minutes`)
    direction: Literal["up", "down"] = "up"  # up: gap-and-go; down: gap reversal
    min_gap: float = Field(default=0.03, gt=0, le=0.5)  # |gap at the window's close| at least this
    gap_basis: GapBasis = "raw"  # the gap min_gap applies to: raw, or net of the market's / sector's
    min_rvol: float = Field(default=2.0, ge=0)  # opening volume at least this x its recent base
    weight: float = Field(default=0.10, gt=0, le=1)
    max_positions: int = Field(default=5, ge=1)
    daily_budget: float = Field(default=1.0, gt=0, le=1)  # buys per session <= this x starting equity
    fractional: bool = False  # fractional shares (needs portfolio.fractional_shares, or fills round down)
    stop: Literal["range_low", "none"] = "range_low"
    target: Literal["none", "prev_close"] = "none"  # prev_close: sell when the gap fills (down only)
    last_entry_minutes_before_close: int = Field(default=60, ge=0)
    exit_minutes_before_close: int = Field(default=10, ge=6)  # before the engine's 5-minute flatten


class OpeningGap(ParamStrategy[OpeningGapParams]):
    name = "opening_gap"
    horizon = "intraday"
    params_model = OpeningGapParams

    def __init__(self, params: OpeningGapParams, env: StrategyEnv | None = None) -> None:
        super().__init__(params, env)
        if params.target == "prev_close" and params.direction == "up":
            raise ValueError(
                "target prev_close is for gap-down reversals (a gap-up's previous close is below)"
            )
        self._session: object = None
        self._budget = 0.0  # what may still be bought this session

    def event_bounds(self) -> tuple[int, float, float]:
        """The opening window and the loosest gap and volume this strategy enters on (for the runner's
        event filter, which must be no stricter)."""
        return self.p.minutes, self.p.min_gap, self.p.min_rvol

    def event_gap_basis(self) -> GapBasis:
        """The gap the rule selects on (the runner's event filter must use the same)."""
        return self.p.gap_basis

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        """Columns `og_signal` (1 on the session's entry bar), `og_stop` (opening range low) and
        `og_target` (previous close), NaN/0 until the window is complete. Causal: each value uses only the
        session's bars up to and including its own, plus the pre-open context."""
        needed = CONTEXT if self.p.gap_basis == "raw" else [*CONTEXT, REFERENCE]
        missing = [c for c in needed if c not in bars.columns]
        if missing:
            raise ValueError(
                f"opening_gap needs the opening scan's context {missing}: set `events:` in the run"
            )
        p = self.p
        calendar = self.env.calendar or MarketCalendar()
        opens, closes = session_bounds(bars, calendar)
        start = pd.DatetimeIndex(bars.index.get_level_values("timestamp")).as_unit("ns").asi8
        blen = bar_length(bars, self.env.bar).value
        window_end = opens + p.minutes * NS_PER_MINUTE
        in_window = start < window_end
        ready = start + blen >= window_end  # the window is complete at this bar's close
        key = [bars.index.get_level_values("symbol"), session_of(bars).to_numpy()]
        high = bars["high"].where(in_window).groupby(key).transform("max").where(ready)
        low = bars["low"].where(in_window).groupby(key).transform("min").where(ready)
        close_k = bars["close"].where(in_window).groupby(key).transform("last").where(ready)
        volume_k = bars["volume"].where(in_window).groupby(key).transform("sum").where(ready)
        gap = close_k / bars["prev_close"] - 1
        if p.gap_basis != "raw":  # NaN (no event) on bars before the reference is known
            gap = gap - bars[REFERENCE]
        rvol = volume_k / bars["rvol_base"].where(bars["rvol_base"] > 0)
        sign = 1.0 if p.direction == "up" else -1.0
        event = ((sign * gap) >= p.min_gap) & (rvol >= p.min_rvol)
        can_enter = (
            ready & ~in_window & (start + blen <= closes - p.last_entry_minutes_before_close * NS_PER_MINUTE)
        )
        trigger = pd.Series(can_enter, index=bars.index) & event & (bars["close"] > high)
        first = trigger & (trigger.groupby(key).cumsum() == 1)
        return pd.DataFrame(
            {"og_signal": first.astype(float), "og_stop": low, "og_target": bars["prev_close"].where(ready)},
            index=bars.index,
        )

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        if ctx.session != self._session:  # a new session: settled cash = the starting equity
            self._session = ctx.session
            self._budget = p.daily_budget * ctx.equity
        if ctx.minutes_to_close() <= p.exit_minutes_before_close:
            return flatten_orders(ctx)
        cs = data.cross_section("close", "og_signal", "og_stop", "og_target")
        orders: list[Order] = []
        held = sum(1 for q in ctx.positions.values() if q != 0)
        for i, symbol in enumerate(cs.symbols):
            position = ctx.position(symbol)
            close = float(cs.values["close"][i])
            pending = ctx.orders_for(symbol)
            if position > 0:
                target = float(cs.values["og_target"][i])
                if p.target == "prev_close" and np.isfinite(target) and close >= target:
                    if any(o.type is OrderType.MARKET for o in pending):
                        continue
                    for o in pending:
                        ctx.cancel(o.id)
                    exit_ = exit_order(ctx, symbol)
                    if exit_ is not None:
                        orders.append(exit_)
                elif p.stop == "range_low" and not pending:
                    stop = float(cs.values["og_stop"][i])
                    if np.isfinite(stop) and stop > 0:
                        orders.append(Order(symbol, Side.SELL, position, OrderType.STOP, stop_price=stop))
                continue
            if pending or cs.values["og_signal"][i] != 1.0 or held >= p.max_positions:
                continue
            order = entry_order(ctx, symbol, p.weight, close, fractional=p.fractional)
            if order is None or order.quantity * close > self._budget:
                continue
            self._budget -= order.quantity * close
            held += 1
            orders.append(order)
        return orders
