"""Overnight persistence (journal 2026-12-21-overnight-persistence; Lou, Polk and Skouras 2019).

Stocks with strong trailing overnight returns tend to keep earning overnight. On each session's auction
point (the official open), rank the tradable universe members by their overnight return (previous close
to open, adjusted) summed in logs over the last `lookback_sessions` nights; the last one used ended at
this very open. Buy the `n_long` strongest at this session's close, equal weight:

- `keep_rank` unset: sell everything at the next opening auction (the exit is sent on the close point).
  Flat all day.
- `keep_rank` set: hold through the day too. A held name stays while it is eligible and ranked within
  `keep_rank`; the others are sold at the close, when their replacements are bought (needs
  `portfolio.net_pending_sells`, or the purchases find no gross room).

It runs on an intraday-entry run's bars (`RunConfig.intraday_entry`): each daily bar as an auction bar at
the open and a close bar at the close (`SESSION_POINT`). An order sent on the auction bar fills on the
name's next bar, the close bar: a market-on-close order decided and sized hours before the close, so the
closing price is only ever the fill. No minute bars are needed for the names (`entry_candidates` is empty).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import date

import numpy as np
import pandas as pd
from pydantic import Field, model_validator

from walkforward.data.calendar import MarketCalendar
from walkforward.data.universe import tradable_on
from walkforward.engine.dataview import DataView
from walkforward.engine.orders import Order
from walkforward.strategies.base import (
    AUCTION,
    SESSION_POINT,
    Context,
    Decision,
    ParamStrategy,
    StrategyParams,
    adjusted_close,
    exit_order,
)

SIGNAL = "onp_overnight"


class OvernightPersistenceParams(StrategyParams):
    lookback_sessions: int = Field(default=21, ge=1, le=250)
    n_long: int = Field(default=10, ge=1)
    keep_rank: int | None = Field(default=None, ge=1)  # None: flat all day
    gross: float = Field(default=1.0, gt=0, le=1)
    min_price: float = Field(default=10.0, ge=0)  # raw open on the decision date
    min_names: int = Field(default=20, ge=1)  # no trade with fewer eligible names

    @model_validator(mode="after")
    def _ranks(self) -> OvernightPersistenceParams:
        if self.keep_rank is not None and self.keep_rank < self.n_long:
            raise ValueError("keep_rank must be at least n_long")
        return self


def overnight_at_open(bars: pd.DataFrame, lookback: int) -> pd.Series:
    """On each auction bar, the sum of the last `lookback` log overnight returns (adjusted auction price
    over the previous session's adjusted close), the night just ended included. NaN on every other bar and
    without the history."""
    price = adjusted_close(bars)[bars[SESSION_POINT].notna()].sort_index(level=["symbol", "timestamp"])
    logs = pd.Series(np.log(price.to_numpy(dtype=float)), index=price.index)
    move = logs.groupby(level="symbol").diff()  # auction bar: since the previous close
    night = move[bars[SESSION_POINT].reindex(price.index) == AUCTION]
    total = night.groupby(level="symbol").transform(lambda x: x.rolling(lookback).sum())
    out: pd.Series = total.reindex(bars.index)
    out.name = SIGNAL
    return out


def select(ranked: Sequence[str], held: Collection[str], n: int, keep_rank: int | None) -> list[str]:
    """The names to own, from `ranked` (strongest first): the best `n`, or with `keep_rank` the held names
    still within it (best first, at most `n`), refilled to `n` from the top."""
    if keep_rank is None:
        return list(ranked[:n])
    kept = [s for s in ranked[:keep_rank] if s in held][:n]
    return kept + [s for s in ranked if s not in kept][: n - len(kept)]


class OvernightPersistence(ParamStrategy[OvernightPersistenceParams]):
    name = "overnight_persistence"
    horizon = "swing"
    needs_universe = True
    params_model = OvernightPersistenceParams

    def entry_candidates(self, daily: pd.DataFrame) -> set[tuple[str, date]]:
        """No minute bars: entries fill at the close, exits at the auction or the close."""
        return set()

    def prepare(self, bars: pd.DataFrame) -> pd.DataFrame:
        if SESSION_POINT not in bars.columns:
            raise ValueError("overnight_persistence needs an intraday_entry run (auction and close bars)")
        return overnight_at_open(bars, self.p.lookback_sessions).to_frame()

    def ranking(self, ctx: Context, data: DataView) -> list[str]:
        """Eligible names, strongest trailing overnight return first (ties by symbol)."""
        env = self.env
        if env.universe is None:
            raise ValueError("overnight_persistence needs the stock universe (run `wf universe build`)")
        calendar = env.calendar or MarketCalendar()
        members = set(tradable_on(env.universe, ctx.session, calendar, env.action_dates, env.exclusion_days))
        cs = data.cross_section("close", SIGNAL)
        # only names with an auction bar at this open are in the cross-section (halted ones are left out)
        ranked = sorted(
            (-float(x), s)
            for s, x, price in zip(cs.symbols, cs.values[SIGNAL], cs.values["close"], strict=True)
            if s in members and np.isfinite(x) and price >= self.p.min_price
        )
        return [s for _, s in ranked]

    def on_bar(self, ctx: Context, data: DataView) -> Decision:
        p = self.p
        open_, close = ctx.calendar.open_close(ctx.session)
        if ctx.timestamp == open_:
            ranked = self.ranking(ctx, data)
            if len(ranked) < p.min_names:
                return {}
            held = {s for s, q in ctx.positions.items() if q > 0}
            return dict.fromkeys(select(ranked, held, p.n_long, p.keep_rank), p.gross / p.n_long)
        if ctx.timestamp != close or p.keep_rank is not None:
            return None
        ctx.cancel_all()  # the rest of an entry cut to the cash or the volume at the close
        exits: list[Order] = []
        for symbol in sorted(ctx.positions):
            order = exit_order(ctx, symbol)
            if order is not None:
                exits.append(order)
        return exits or None
